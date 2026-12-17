#include "audio.h"
#include "foley.h"
#include "identity.h"

#include <QElapsedTimer>
#include <QTimer>
#include <array>
#include <atomic>
#include <charconv>
#include <chrono>
#include <cstring>
#include <map>
#include <pipewire/filter.h>
#include <pipewire/pipewire.h>
#include <spa/param/audio/format-utils.h>
#include <string>
#include <unistd.h>
#include <utility>
#include <vector>

namespace silver {
namespace {
using Id = uint32_t;
constexpr Id none = PW_ID_ANY;
using Clock = std::chrono::steady_clock;

const char *prop(const spa_dict *props, const char *key) {
    auto v = props ? spa_dict_lookup(props, key) : nullptr;
    return v ? v : "";
}
Id number(const spa_dict *props, const char *key) {
    const auto *v = prop(props, key);
    Id n;
    auto end = v + std::strlen(v);
    auto r = std::from_chars(v, end, n);
    return r.ec == std::errc() && r.ptr == end ? n : none;
}

struct Edge {
    Id src = none, out = none, dst = none, in = none;
    bool operator==(const Edge &) const = default;
};
struct Port {
    Id node;
    std::string channel;
    bool output;
};
struct Node {
    Id client;
    std::string binary;
};
struct Block {
    uint64_t epoch;
    Reading value;
    Clock::time_point time;
};
struct Lock {
    pw_thread_loop *loop;
    explicit Lock(pw_thread_loop *l) : loop(l) { pw_thread_loop_lock(l); }
    ~Lock() { pw_thread_loop_unlock(loop); }
};
} // namespace

struct Audio::Graph {
    pw_thread_loop *loop = nullptr;
    pw_context *context = nullptr;
    pw_core *core = nullptr;
    pw_registry *registry = nullptr;
    pw_filter *filter = nullptr;
    pw_stream *stream = nullptr;
    spa_hook coreHook{}, registryHook{}, filterHook{}, streamHook{};
    void *inputs[2] = {};
    std::atomic_bool failed = false;
    bool started = false, active = false;
    QElapsedTimer foleyLife;
    unsigned looping = 0;
    std::unique_ptr<Foley> foley;

    // Only the PipeWire control loop may inspect or mutate the routing maps.
    struct Client {
        Graph *graph = nullptr;
        pw_client *proxy = nullptr;
        spa_hook hook{};
        Id pid = none;
        std::string binary;
    };
    // A global_remove event can arrive before the server's corresponding
    // remove_id. Retire vanished objects behind a protocol barrier so that
    // a local cleanup never sends a second destroy for a dead resource.
    std::map<int, std::vector<pw_proxy *>> retired;
    int linkBarrier = -1;
    int retire(std::vector<pw_proxy *> proxies) {
        const int seq = started ? pw_core_sync(core, PW_ID_CORE, 0) : -1;
        if (seq >= 0) {
            retired.emplace(seq, std::move(proxies));
        } else {
            for (auto *p : proxies)
                pw_proxy_destroy(p);
        }
        return seq;
    }
    void flushRetired(int seq) {
        auto it = retired.find(seq);
        if (it == retired.end())
            return;
        for (auto *p : it->second)
            pw_proxy_destroy(p);
        retired.erase(it);
        // Both old proxies have been released in protocol order. A new
        // pair may now claim the exclusive FL and FR ports atomically.
        if (seq == linkBarrier) {
            linkBarrier = -1;
            if (started && !failed.load())
                reconcile();
        }
    }
    std::map<Id, Client> clients;
    std::map<Id, Node> nodes;
    std::map<Id, Port> ports;
    std::map<Id, Edge> links;
    std::string binary;
    Id pid = none;
    pw_proxy *owned[2] = {};
    std::array<Edge, 2> requested{};
    uint64_t generation = 0;
    // RT -> GUI SPSC queue. The gate is zero until both exact links exist.
    std::atomic<uint64_t> gate = 0;
    std::atomic<Id> targetNode = 0;
    Integrator meter;
    std::array<Block, 256> queue{};
    std::atomic_uint write = 0, read = 0;
    uint64_t lastEpoch = 0;
    Clock::time_point lastTime{};
    Reading previous;

    static void processInput(void *data, spa_io_position *pos) noexcept {
        auto &g = *static_cast<Graph *>(data);
        if (!pos || !g.inputs[0] || !g.inputs[1])
            return;
        auto n = static_cast<unsigned>(pos->clock.duration);
        auto epoch = g.gate.load(std::memory_order_acquire);
        auto *l = static_cast<const float *>(pw_filter_get_dsp_buffer(g.inputs[0], n));
        auto *r = static_cast<const float *>(pw_filter_get_dsp_buffer(g.inputs[1], n));
        if (!epoch || !l || !r)
            return;
        auto result = g.meter.process(l, r, n, pos->clock.rate.denom, epoch);
        unsigned head = g.write.load(std::memory_order_relaxed);
        unsigned next = (head + 1) % g.queue.size();
        if (next == g.read.load(std::memory_order_acquire))
            return;
        g.queue[head] = {epoch, result, Clock::now()};
        g.write.store(next, std::memory_order_release);
    }

    Reading consume() {
        const auto epoch = gate.load();
        if (epoch != lastEpoch) {
            previous = {};
            lastEpoch = epoch;
        }
        Reading result = previous;
        result.peak[0] = result.peak[1] = 0;
        auto head = write.load(std::memory_order_acquire);
        auto tail = read.load(std::memory_order_relaxed);
        const auto now = Clock::now();
        while (tail != head) {
            auto &b = queue[tail];
            if (b.epoch == epoch && now - b.time < std::chrono::milliseconds(180)) {
                for (int ch = 0; ch < 2; ch++) {
                    result.rms[ch] = b.value.rms[ch];
                    result.peak[ch] = std::max(result.peak[ch], b.value.peak[ch]);
                }
                lastTime = b.time;
            }
            tail = (tail + 1) % queue.size();
        }
        read.store(tail, std::memory_order_release);
        if (now - lastTime > std::chrono::milliseconds(180))
            result = {};
        result.node = targetNode.load();
        if (!epoch || epoch != gate.load())
            return {};
        return previous = result;
    }

    static void processOutput(void *data) noexcept {
        auto &g = *static_cast<Graph *>(data);
        pw_buffer *buf = pw_stream_dequeue_buffer(g.stream);
        if (!buf)
            return;
        auto *d = buf->buffer->datas;
        if (d && d[0].data && d[0].chunk) {
            auto limit = d[0].maxsize / (2 * sizeof(float));
            auto frames = std::min<uint64_t>(limit, buf->requested ? buf->requested : limit);
            g.foley->mix(static_cast<float *>(d[0].data), frames);
            d[0].chunk->offset = 0;
            d[0].chunk->stride = 2 * sizeof(float);
            d[0].chunk->size = frames * 2 * sizeof(float);
        }
        pw_stream_queue_buffer(g.stream, buf);
    }

    void enableFoley(bool on) {
        if (!stream || active == on)
            return;
        Lock lock(loop);
        if (pw_stream_set_active(stream, on) >= 0)
            active = on;
    }
    void createFoley(const QString &dir) {
        foley = std::make_unique<Foley>(dir);
        stream = pw_stream_new(
            core, "Silverface · mechanical Foley",
            pw_properties_new(PW_KEY_APP_NAME, "Silverface Foley", PW_KEY_NODE_NAME, "silverface.foley",
                              PW_KEY_NODE_DESCRIPTION, "Silverface · transport", PW_KEY_MEDIA_CLASS,
                              "Stream/Output/Audio", PW_KEY_MEDIA_TYPE, "Audio", PW_KEY_MEDIA_CATEGORY,
                              "Playback", PW_KEY_MEDIA_ROLE, "Notification", "silverface.unmonitored",
                              "true", nullptr));
        if (!stream)
            return;
        static const pw_stream_events events = [] {
            pw_stream_events ev{};
            ev.version = PW_VERSION_STREAM_EVENTS;
            ev.process = processOutput;
            return ev;
        }();
        pw_stream_add_listener(stream, &streamHook, &events, this);
        uint8_t bytes[1024];
        spa_pod_builder b = SPA_POD_BUILDER_INIT(bytes, sizeof(bytes));
        spa_audio_info_raw info{};
        info.format = SPA_AUDIO_FORMAT_F32;
        info.rate = 48000;
        info.channels = 2;
        info.position[0] = SPA_AUDIO_CHANNEL_FL;
        info.position[1] = SPA_AUDIO_CHANNEL_FR;
        const spa_pod *format = spa_format_audio_raw_build(&b, SPA_PARAM_EnumFormat, &info);
        auto flags =
            static_cast<pw_stream_flags>(PW_STREAM_FLAG_AUTOCONNECT | PW_STREAM_FLAG_MAP_BUFFERS |
                                         PW_STREAM_FLAG_RT_PROCESS | PW_STREAM_FLAG_INACTIVE);
        if (pw_stream_connect(stream, PW_DIRECTION_OUTPUT, PW_ID_ANY, flags, &format, 1) < 0) {
            pw_stream_destroy(stream);
            stream = nullptr;
        }
    }

    static void clientInfo(void *data, const pw_client_info *info) {
        auto &c = *static_cast<Client *>(data);
        if (!info->props)
            return;
        const Id reported = number(info->props, PW_KEY_APP_PROCESS_ID);
        const Id peer = number(info->props, PW_KEY_SEC_PID);
        c.pid = number(info->props, PW_KEY_SEC_UID) == getuid() ? peer : none;
        // Native client metadata cannot override the protocol credentials.
        // Debian starts pipewire-pulse via a symlink to the pipewire binary.
        // Only that local broker may advertise the original Pulse process.
        if (c.pid != none && reported != none && peer != reported &&
            !std::strcmp(prop(info->props, "pulse.server.type"), "unix")) {
            const auto path = QStringLiteral("/proc/%1/").arg(peer);
            const auto executable = QFileInfo(path + "exe").symLinkTarget();
            QFile name(path + "comm");
            if (!executable.isEmpty() && name.open(QFile::ReadOnly) &&
                name.readLine().trimmed() == "pipewire-pulse" &&
                executable == QFileInfo("/usr/bin/pipewire-pulse").canonicalFilePath())
                c.pid = reported;
        }
        c.binary = prop(info->props, PW_KEY_APP_PROCESS_BINARY);
        c.graph->reconcile();
    }

    static void add(void *data, Id id, Id, const char *type, Id version, const spa_dict *p) {
        auto &g = *static_cast<Graph *>(data);
        if (!std::strcmp(type, PW_TYPE_INTERFACE_Client)) {
            auto &c = g.clients[id];
            c.graph = &g;
            c.proxy = static_cast<pw_client *>(
                pw_registry_bind(g.registry, id, type, std::min<Id>(version, PW_VERSION_CLIENT), 0));
            if (c.proxy) {
                static const pw_client_events events = [] {
                    pw_client_events e{};
                    e.version = PW_VERSION_CLIENT_EVENTS;
                    e.info = clientInfo;
                    return e;
                }();
                pw_client_add_listener(c.proxy, &c.hook, &events, &c);
            }
        } else if (!std::strcmp(type, PW_TYPE_INTERFACE_Node)) {
            if (std::strcmp(prop(p, PW_KEY_MEDIA_CLASS), "Stream/Output/Audio") ||
                !std::strcmp(prop(p, PW_KEY_NODE_NAME), "silverface.foley") ||
                !std::strcmp(prop(p, "silverface.unmonitored"), "true"))
                return;
            g.nodes[id] = {number(p, PW_KEY_CLIENT_ID), prop(p, PW_KEY_APP_PROCESS_BINARY)};
        } else if (!std::strcmp(type, PW_TYPE_INTERFACE_Port)) {
            auto channel = std::string(prop(p, PW_KEY_AUDIO_CHANNEL));
            if (channel != "FL" && channel != "FR" && channel != "MONO")
                return;
            if (!std::strcmp(prop(p, PW_KEY_PORT_MONITOR), "true"))
                return;
            g.ports[id] = {number(p, PW_KEY_NODE_ID), channel,
                           !std::strcmp(prop(p, PW_KEY_PORT_DIRECTION), "out")};
        } else if (!std::strcmp(type, PW_TYPE_INTERFACE_Link)) {
            g.links[id] = {number(p, PW_KEY_LINK_OUTPUT_NODE), number(p, PW_KEY_LINK_OUTPUT_PORT),
                           number(p, PW_KEY_LINK_INPUT_NODE), number(p, PW_KEY_LINK_INPUT_PORT)};
        } else
            return;
        g.reconcile();
    }

    static void remove(void *data, Id id) {
        auto &g = *static_cast<Graph *>(data);
        if (auto it = g.clients.find(id); it != g.clients.end()) {
            if (it->second.proxy) {
                spa_hook_remove(&it->second.hook);
                g.retire({reinterpret_cast<pw_proxy *>(it->second.proxy)});
            }
            g.clients.erase(it);
        }
        g.links.erase(id);
        g.ports.erase(id);
        g.nodes.erase(id);
        g.reconcile();
    }

    std::array<Edge, 2> route() const {
        if (pid == none || !filter)
            return {};
        const auto self = pw_filter_get_node_id(filter);
        if (self == none)
            return {};
        Id src = none;
        for (const auto &[id, node] : nodes) {
            auto it = clients.find(node.client);
            if (it == clients.end())
                continue;
            auto &c = it->second;
            if (c.pid != pid || (!c.binary.empty() && c.binary != binary) ||
                (!node.binary.empty() && node.binary != binary))
                continue;
            if (src != none)
                return {}; // Ambiguous output, never sum.
            src = id;
        }
        if (src == none)
            return {};
        Id in[2] = {none, none}, out[2] = {none, none}, mono = none;
        for (const auto &[id, p] : ports) {
            if (p.channel == "MONO") {
                if (p.output && p.node == src)
                    mono = id;
                continue;
            }
            int i = p.channel == "FR";
            if (p.node == src && p.output)
                out[i] = id;
            if (p.node == self && !p.output)
                in[i] = id;
        }
        if (out[0] == none && out[1] == none)
            out[0] = out[1] = mono;
        if (out[0] == none || out[1] == none || in[0] == none || in[1] == none)
            return {};
        return {Edge{src, out[0], self, in[0]}, Edge{src, out[1], self, in[1]}};
    }
    void revoke() {
        gate.store(0);
        targetNode.store(0);
    }
    void releaseLinks() {
        revoke();
        // D-Bus and the IPC socket can report process death before
        // registry.global_remove. Always fence the pair, even if the old
        // node and its ports still appear in our local registry snapshot.
        std::vector<pw_proxy *> old;
        for (auto &proxy : owned) {
            if (proxy)
                old.push_back(std::exchange(proxy, nullptr));
        }
        requested = {};
        if (!old.empty())
            linkBarrier = retire(std::move(old));
    }
    void reconcile() {
        if (linkBarrier >= 0)
            return;
        auto wanted = route();
        if (wanted != requested) {
            releaseLinks();
            if (linkBarrier >= 0)
                return;
            requested = wanted;
            if (wanted[0].src == none)
                return;
            for (unsigned i = 0; i < 2; i++) {
                auto edge = wanted[i];
                pw_properties *props = pw_properties_new(PW_KEY_LINK_PASSIVE, "true",
                                                         PW_KEY_OBJECT_LINGER, "false", nullptr);
                pw_properties_setf(props, PW_KEY_LINK_OUTPUT_NODE, "%u", edge.src);
                pw_properties_setf(props, PW_KEY_LINK_OUTPUT_PORT, "%u", edge.out);
                pw_properties_setf(props, PW_KEY_LINK_INPUT_NODE, "%u", edge.dst);
                pw_properties_setf(props, PW_KEY_LINK_INPUT_PORT, "%u", edge.in);
                owned[i] = static_cast<pw_proxy *>(pw_core_create_object(
                    core, "link-factory", PW_TYPE_INTERFACE_Link, PW_VERSION_LINK, &props->dict, 0));
                pw_properties_free(props);
            }
        }
        if (wanted[0].src == none) {
            revoke();
            return;
        }
        unsigned got[2] = {};
        for (const auto &[_, edge] : links) {
            if (edge.dst != wanted[0].dst)
                continue;
            if (edge == wanted[0])
                ++got[0];
            else if (edge == wanted[1])
                ++got[1];
            else {
                revoke();
                return;
            }
        }
        if (got[0] != 1 || got[1] != 1 || !owned[0] || !owned[1]) {
            revoke();
            return;
        }
        if (!gate.load()) {
            targetNode.store(wanted[0].src);
            gate.store(++generation, std::memory_order_release);
        }
    }
    void select(const QString &player, qint64 process) {
        if (!started)
            return;
        const bool valid = playerProcess(player, process);
        Lock lock(loop);
        pid = valid ? Id(process) : none;
        binary = valid ? player.toStdString() : std::string();
        reconcile();
    }

    bool open(const QString &directory, bool mute) {
        loop = pw_thread_loop_new("silverface-control", nullptr);
        if (!loop)
            return false;
        context = pw_context_new(pw_thread_loop_get_loop(loop), nullptr, 0);
        if (!context)
            return false;
        core = pw_context_connect(context, nullptr, 0);
        if (!core)
            return false;
        static const pw_core_events coreEvents = [] {
            pw_core_events e{};
            e.version = PW_VERSION_CORE_EVENTS;
            e.done = [](void *data, Id id, int seq) {
                if (id == PW_ID_CORE)
                    static_cast<Graph *>(data)->flushRetired(seq);
            };
            e.error = [](void *data, Id id, int, int res, const char *message) {
                auto &g = *static_cast<Graph *>(data);
                if (res == -EPIPE || res == -ECONNRESET || (id == PW_ID_CORE && res == -EPROTO)) {
                    g.revoke();
                    g.failed.store(true);
                }
                qWarning("Silverface PipeWire: %s", message);
            };
            return e;
        }();
        pw_core_add_listener(core, &coreHook, &coreEvents, this);
        registry = pw_core_get_registry(core, PW_VERSION_REGISTRY, 0);
        if (!registry)
            return false;
        static const pw_registry_events registryEvents = {PW_VERSION_REGISTRY_EVENTS, add, remove};
        pw_registry_add_listener(registry, &registryHook, &registryEvents, this);
        filter =
            pw_filter_new(core, "Silverface VU",
                          pw_properties_new(PW_KEY_NODE_NAME, "silverface.vu", PW_KEY_NODE_DESCRIPTION,
                                            "Silverface · isolated stereo VU", PW_KEY_MEDIA_CLASS,
                                            "Audio/Filter", PW_KEY_MEDIA_TYPE, "Audio",
                                            PW_KEY_MEDIA_CATEGORY, "Filter", PW_KEY_NODE_AUTOCONNECT,
                                            "false", PW_KEY_NODE_PASSIVE, "true", "node.dont-fallback",
                                            "true", PW_KEY_NODE_DONT_RECONNECT, "true", nullptr));
        if (!filter)
            return false;
        static const pw_filter_events filterEvents = [] {
            pw_filter_events e{};
            e.version = PW_VERSION_FILTER_EVENTS;
            e.process = processInput;
            e.state_changed = [](void *data, pw_filter_state, pw_filter_state state, const char *) {
                auto &g = *static_cast<Graph *>(data);
                if (state == PW_FILTER_STATE_ERROR) {
                    g.revoke();
                    g.failed.store(true);
                } else if (state >= PW_FILTER_STATE_PAUSED)
                    g.reconcile();
            };
            return e;
        }();
        pw_filter_add_listener(filter, &filterHook, &filterEvents, this);
        for (int i = 0; i != 2; i++) {
            inputs[i] = pw_filter_add_port(
                filter, PW_DIRECTION_INPUT, PW_FILTER_PORT_FLAG_MAP_BUFFERS, sizeof(void *),
                pw_properties_new(PW_KEY_FORMAT_DSP, "32 bit float mono audio", PW_KEY_PORT_NAME,
                                  i ? "tap_FR" : "tap_FL", PW_KEY_AUDIO_CHANNEL, i ? "FR" : "FL",
                                  "port.exclusive", "true", nullptr),
                nullptr, 0);
            if (!inputs[i])
                return false;
        }
        if (pw_filter_connect(filter, PW_FILTER_FLAG_RT_PROCESS, nullptr, 0) < 0)
            return false;
        if (!mute)
            createFoley(directory);
        started = pw_thread_loop_start(loop) >= 0;
        return started;
    }
    ~Graph() {
        if (started)
            pw_thread_loop_stop(loop);
        started = false;
        releaseLinks();
        while (!retired.empty())
            flushRetired(retired.begin()->first);
        if (stream)
            pw_stream_destroy(stream);
        if (filter)
            pw_filter_destroy(filter);
        for (auto &[_, c] : clients)
            if (c.proxy)
                pw_proxy_destroy(reinterpret_cast<pw_proxy *>(c.proxy));
        if (registry)
            pw_proxy_destroy(reinterpret_cast<pw_proxy *>(registry));
        if (core)
            pw_core_disconnect(core);
        if (context)
            pw_context_destroy(context);
        if (loop)
            pw_thread_loop_destroy(loop);
    }
};

Audio::Audio(QString directory, bool muted, QObject *parent)
    : QObject(parent), directory_(std::move(directory)), muted_(muted) {
    pw_init(nullptr, nullptr);
    connectGraph();
    auto *timer = new QTimer(this);
    connect(timer, &QTimer::timeout, this, [this] {
        if (!online())
            connectGraph();
        else if (graph_->active && !graph_->looping && graph_->foleyLife.hasExpired(900))
            graph_->enableFoley(false);
    });
    timer->start(1000);
}
Audio::~Audio() {
    graph_.reset();
    pw_deinit();
}
bool Audio::online() const {
    return graph_ && graph_->started && !graph_->failed;
}
void Audio::connectGraph() {
    graph_ = std::make_unique<Graph>();
    if (!graph_->open(directory_, muted_))
        graph_.reset();
    else
        graph_->select(player_, pid_);
}
void Audio::select(const QString &player, qint64 process) {
    if (player_ == player && process == pid_)
        return;
    player_ = player;
    pid_ = process;
    if (online())
        graph_->select(player_, pid_);
}
void Audio::trigger(Sound sound) {
    if (!online() || !graph_->stream)
        return;
    graph_->foley->trigger(sound);
    graph_->foleyLife.start();
    graph_->enableFoley(true);
}
void Audio::loops(bool whine, bool hiss) {
    if (!online() || !graph_->stream)
        return;
    unsigned mask = unsigned(whine) | (unsigned(hiss) << 1);
    if (mask == graph_->looping)
        return;
    graph_->looping = mask;
    graph_->foley->loops(whine, hiss);
    graph_->foleyLife.start();
    if (mask)
        graph_->enableFoley(true);
}
Reading Audio::read() {
    return online() ? graph_->consume() : Reading{};
}
} // namespace silver
