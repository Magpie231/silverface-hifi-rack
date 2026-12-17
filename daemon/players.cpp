#include "players.h"
#include "identity.h"

#include <QDBusArgument>
#include <QDBusConnectionInterface>
#include <QDBusPendingCallWatcher>
#include <QDBusPendingReply>
#include <QDir>
#include <QFileInfo>
#include <QJsonDocument>
#include <QRegularExpression>
#include <QStandardPaths>
#include <QTimer>
#include <QUrl>
#include <algorithm>
#include <cmath>
#include <sys/socket.h>
#include <unistd.h>

namespace silver {
namespace {
const QString path = "/org/mpris/MediaPlayer2";
const QString propertiesApi = "org.freedesktop.DBus.Properties";
const QString playerApi = "org.mpris.MediaPlayer2.Player";
const QString ipc = "@mpv-ipc";

QString familyOf(const QString &service) {
    static const QRegularExpression re(
        R"(^org\.mpris\.MediaPlayer2\.(audacious|mpv)(?:\.[A-Za-z0-9_-]+)*$)");
    return re.match(service).captured(1);
}
QString clean(QString text) {
    return text.simplified().left(2048);
}
QString shortName(const QString &url) {
    return clean(QUrl::fromUserInput(url).fileName(QUrl::FullyDecoded));
}
QVariantMap unpack(const QVariant &v) {
    if (v.metaType() == QMetaType::fromType<QDBusArgument>())
        return qdbus_cast<QVariantMap>(v.value<QDBusArgument>());
    return v.toMap();
}
QDBusMessage call(const QString &owner, const QString &api, const QString &name) {
    return QDBusMessage::createMethodCall(owner, path, api, name);
}
} // namespace

double Player::at(qint64 now) const {
    const double t =
        position + (status == "play" ? rate * std::max<qint64>(0, now - sampleTime) * .001 : 0);
    return duration > 0 ? std::clamp(t, 0., duration) : std::max(0., t);
}

QString Players::pluginFile() {
    const auto config = QStandardPaths::writableLocation(QStandardPaths::GenericConfigLocation);
    const QStringList paths = {
        config + "/mpv/scripts/mpris.so",  config + "/mpv/scripts/mpv-mpris.so",
        "/etc/mpv/scripts/mpris.so",       "/usr/lib/mpv-mpris/mpris.so",
        "/usr/share/mpv/scripts/mpris.so", "/usr/local/share/mpv/scripts/mpris.so"};
    for (const auto &f : paths)
        if (QFileInfo(f).isFile())
            return f;
    return {};
}

Players::Players(QString socketPath, QObject *parent)
    : QObject(parent), socketPath_(std::move(socketPath)) {
    clock_.start();
    if (bus_.isConnected()) {
        bus_.connect("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                     "NameOwnerChanged", this, SLOT(nameChanged(QString, QString, QString)));
        bus_.connect({}, path, propertiesApi, "PropertiesChanged", this,
                     SLOT(properties(QDBusMessage)));
        bus_.connect({}, path, playerApi, "Seeked", this, SLOT(properties(QDBusMessage)));
        if (auto *iface = bus_.interface()) {
            auto names = iface->registeredServiceNames().value();
            for (const auto &name : names)
                if (!familyOf(name).isEmpty())
                    addService(name, iface->serviceOwner(name).value());
        }
    }
    connect(&socket_, &QLocalSocket::connected, this, &Players::observe);
    connect(&socket_, &QLocalSocket::readyRead, this, &Players::readSocket);
    connect(&socket_, &QLocalSocket::disconnected, this, [this] {
        endpoints_.remove(ipc);
        pending_.clear();
        observed_ = {};
        choose();
    });
    auto *timer = new QTimer(this);
    connect(timer, &QTimer::timeout, this, &Players::discover);
    timer->start(500);
    discover();
}

void Players::nameChanged(const QString &name, const QString &, const QString &newOwner) {
    if (familyOf(name).isEmpty())
        return;
    endpoints_.remove(name);
    if (!newOwner.isEmpty())
        addService(name, newOwner);
    choose();
}

void Players::addService(const QString &name, const QString &owner) {
    if (owner.isEmpty() || !bus_.interface())
        return;
    const auto pid = bus_.interface()->servicePid(owner).value();
    const auto family = familyOf(name);
    if (!playerProcess(family, pid))
        return;
    auto &p = endpoints_[name];
    p.pid = pid;
    p.family = family;
    p.api = "MPRIS2";
    p.owner = owner;
    refresh(name);
}

void Players::discover() {
    for (const auto &key : endpoints_.keys())
        if (key != ipc)
            refresh(key);
    if (socket_.state() == QLocalSocket::UnconnectedState && !socketPath_.isEmpty()) {
        QFileInfo file(socketPath_);
        if (file.exists() && file.ownerId() == getuid() && !file.isSymLink())
            socket_.connectToServer(socketPath_);
    }
}

void Players::properties(const QDBusMessage &msg) {
    for (auto it = endpoints_.cbegin(); it != endpoints_.cend(); ++it)
        if (it->owner == msg.service())
            refresh(it.key());
}

void Players::refresh(const QString &key) {
    auto it = endpoints_.find(key);
    if (it == endpoints_.end() || it->pending || key == ipc)
        return;
    it->pending = true;
    const auto owner = it->owner;
    auto msg = call(owner, propertiesApi, "GetAll");
    msg << playerApi;
    auto *watch = new QDBusPendingCallWatcher(bus_.asyncCall(msg, 1200), this);
    connect(watch, &QDBusPendingCallWatcher::finished, this, [this, key, owner](auto *w) {
        QDBusPendingReply<QVariantMap> reply = *w;
        w->deleteLater();
        auto it = endpoints_.find(key);
        if (it == endpoints_.end() || it->owner != owner)
            return;
        Player &p = it.value();
        p.pending = false;
        if (reply.isError()) {
            p.ready = false;
            choose();
            return;
        }
        const auto values = reply.value();
        const auto now = clock_.elapsed();
        const auto status = values.value("PlaybackStatus").toString();
        const auto meta = unpack(values.value("Metadata"));
        const auto was = p.at(now);
        const auto oldTitle = p.title;
        p.title = clean(meta.value("xesam:title").toString());
        if (p.title.isEmpty())
            p.title = shortName(meta.value("xesam:url").toString());
        auto artist = meta.value("xesam:artist");
        p.artist = clean(artist.toStringList().join(", "));
        if (p.artist.isEmpty())
            p.artist = clean(artist.toString());
        p.status = status == "Playing" ? "play" : status == "Paused" ? "pause" : "stop";
        p.duration = std::max(0., meta.value("mpris:length").toLongLong() / 1e6);
        p.position = values.contains("Position") ? values.value("Position").toLongLong() / 1e6
                     : oldTitle == p.title       ? was
                                                 : 0.;
        p.rate = values.value("Rate", 1.).toDouble();
        if (now - p.volumeWrite > 280)
            p.volume = std::clamp(values.value("Volume", 1.).toDouble(), 0., 1.);
        p.sampleTime = now;
        p.ready = true;
        choose();
    });
}

void Players::send(const QJsonArray &args) {
    if (socket_.state() == QLocalSocket::ConnectedState)
        socket_.write(QJsonDocument(QJsonObject{{"command", args}}).toJson(QJsonDocument::Compact) +
                      '\n');
}

void Players::observe() {
    // A path alone does not establish player identity. Authenticate the
    // peer and use its PID as the tap key even with several mpv windows.
    struct ucred peer{};
    socklen_t n = sizeof(peer);
    if (getsockopt(socket_.socketDescriptor(), SOL_SOCKET, SO_PEERCRED, &peer, &n) < 0 ||
        peer.uid != getuid() || !playerProcess("mpv", peer.pid)) {
        socket_.abort();
        return;
    }
    auto &p = endpoints_[ipc];
    p.family = "mpv";
    p.pid = peer.pid;
    p.api = "JSON IPC";
    int id = 0;
    for (const auto *key : {"time-pos", "duration", "volume", "pause", "idle-active", "speed",
                            "metadata", "media-title", "filename"})
        send({"observe_property", ++id, key});
}

void Players::readSocket() {
    pending_ += socket_.readAll();
    if (pending_.size() > 2 * 1024 * 1024) {
        socket_.abort();
        return;
    }
    for (;;) {
        auto end = pending_.indexOf('\n');
        if (end < 0)
            break;
        auto obj = QJsonDocument::fromJson(pending_.left(end)).object();
        pending_.remove(0, end + 1);
        if (obj.value("event") == "property-change")
            observed_[obj.value("name").toString()] = obj.value("data");
    }
    if (!endpoints_.contains(ipc))
        return;
    auto &p = endpoints_[ipc];
    const auto now = clock_.elapsed();
    p.status = observed_.value("idle-active").toBool() ? "stop"
               : observed_.value("pause").toBool()     ? "pause"
                                                       : "play";
    p.rate = observed_.value("speed").toDouble(1);
    p.position = observed_.value("time-pos").toDouble();
    p.duration = observed_.value("duration").toDouble();
    if (now - p.volumeWrite > 200)
        p.volume = std::clamp(observed_.value("volume").toDouble(100) / 100., 0., 1.);
    auto metadata = observed_.value("metadata").toObject();
    p.artist = clean(metadata.value("artist").toString(metadata.value("ARTIST").toString()));
    p.title = clean(metadata.value("title").toString(metadata.value("TITLE").toString()));
    if (p.title.isEmpty())
        p.title = clean(observed_.value("media-title").toString());
    if (p.title.isEmpty())
        p.title = clean(observed_.value("filename").toString());
    p.sampleTime = now;
    p.ready = observed_.contains("idle-active") && observed_.contains("pause");
    choose();
}

void Players::choose() {
    QString best;
    int high = -1;
    for (auto it = endpoints_.cbegin(); it != endpoints_.cend(); ++it) {
        const auto &p = *it;
        if (!p.ready || (mode_ == "aud" && p.family != "audacious") ||
            (mode_ == "mpv" && p.family != "mpv"))
            continue;
        if (it.key() == ipc) {
            bool duplicate = false;
            for (const auto &other : std::as_const(endpoints_))
                if (other.pid == p.pid && other.ready && other.api == "MPRIS2")
                    duplicate = true;
            if (duplicate)
                continue;
        }
        int score = p.status == "play" ? 100 : p.status == "pause" ? 50 : 0;
        if (selected_ == it.key())
            score += 10;
        if (p.family == "audacious")
            score += 2;
        if (p.api == "MPRIS2")
            score += 1;
        if (score > high) {
            best = it.key();
            high = score;
        }
    }
    selected_ = best;
}

Player Players::current() const {
    auto p = endpoints_.value(selected_);
    p.position = p.at(clock_.elapsed());
    return p;
}
void Players::setMode(const QString &mode) {
    if (mode != "auto" && mode != "aud" && mode != "mpv")
        return;
    mode_ = mode;
    choose();
}
void Players::command(const QString &key, double offset) {
    if (selected_.isEmpty())
        return;
    const bool seek = key == "ff" || key == "rew";
    if (selected_ == ipc) {
        if (seek)
            send({"seek", offset, "relative+exact"});
        else if (key == "prev")
            send({"playlist-prev", "weak"});
        else if (key == "next")
            send({"playlist-next", "weak"});
        else if (key == "play" || key == "pause")
            send({"set_property", "pause", key == "pause"});
        else if (key == "stop")
            send({"stop"});
    } else {
        static const QMap<QString, QString> names = {
            {"play", "Play"}, {"pause", "Pause"}, {"stop", "Stop"}, {"prev", "Previous"},
            {"next", "Next"}, {"ff", "Seek"},     {"rew", "Seek"}};
        if (!names.contains(key))
            return;
        auto msg = call(endpoints_[selected_].owner, playerApi, names.value(key));
        if (seek)
            msg << qint64(std::llround(offset * 1e6));
        bus_.asyncCall(msg, 1000);
        QTimer::singleShot(65, this, [this, key = selected_] { refresh(key); });
    }
}
void Players::setVolume(double value) {
    if (selected_.isEmpty() || !std::isfinite(value))
        return;
    auto &p = endpoints_[selected_];
    p.volume = std::clamp(value, 0., 1.);
    p.volumeWrite = clock_.elapsed();
    if (selected_ == ipc) {
        send({"set_property", "volume", p.volume * 100.});
    } else {
        auto msg = call(p.owner, propertiesApi, "Set");
        msg << playerApi << QStringLiteral("Volume") << QVariant::fromValue(QDBusVariant(p.volume));
        bus_.asyncCall(msg, 1000);
    }
}
} // namespace silver
