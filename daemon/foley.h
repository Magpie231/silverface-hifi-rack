#pragma once

#include "audio.h"
#include <QFile>
#include <QtEndian>
#include <array>
#include <atomic>
#include <cmath>
#include <vector>

namespace silver {
// The UI writes only bit masks. DSP voices and cursors are private to the
// playback callback. Samples are loaded before the graph can become active.
class Foley {
  public:
    explicit Foley(const QString &dir) {
        static constexpr const char *names[] = {"play_solenoid", "stop_brake",     "button_click",
                                                "toggle_snap",   "rew_whine_loop", "knob_detent",
                                                "tape_hiss_bed"};
        for (unsigned i = 0; i != NSounds; ++i) {
            QFile f(dir + "/" + names[i] + ".wav");
            if (!f.open(QFile::ReadOnly) || !decode(f.readAll(), audio_[i]))
                qWarning("Invalid Foley asset %s", qPrintable(f.fileName()));
            pos_[i] = audio_[i].size();
        }
        pos_[Whine] = pos_[Hiss] = 0;
    }

    void trigger(Sound s) { triggers_.fetch_or(1u << s); }
    void loops(bool whine, bool hiss) {
        loops_.store((unsigned(whine) << Whine) | (unsigned(hiss) << Hiss));
    }

    void mix(float *out, unsigned frames) noexcept {
        static constexpr float gain[] = {.16f, .14f, .1f, .11f, .035f, .038f, .003f};
        const unsigned pending = triggers_.exchange(0);
        const unsigned loops = loops_.load();
        std::fill_n(out, frames * 2, 0.f);
        for (unsigned v = 0; v != NSounds; ++v) {
            auto &samples = audio_[v];
            if (samples.empty())
                continue;
            const bool loop = (v == Whine || v == Hiss);
            if (pending & (1u << v)) {
                // Short crossfade prevents a chopped tail on rapid detents.
                tail_[v] = pos_[v];
                pos_[v] = 0;
            }
            const bool on = loops & (1u << v);
            for (unsigned i = 0; i < frames; ++i) {
                if (loop) {
                    ramp_[v] = std::clamp(ramp_[v] + (on ? 1.f / 2400 : -1.f / 3840), 0.f, 1.f);
                    if (ramp_[v] == 0.f) {
                        pos_[v] = 0;
                        break;
                    }
                    if (pos_[v] >= samples.size())
                        pos_[v] = 0;
                } else if (pos_[v] >= samples.size())
                    break;
                const auto p = pos_[v];
                for (int ch = 0; ch != 2; ++ch) {
                    float sample = samples[pos_[v]++];
                    if (!loop && p < 480 && tail_[v] + p + ch < samples.size())
                        sample += samples[tail_[v] + p + ch] * (1.f - p / 480.f);
                    out[i * 2 + ch] += gain[v] * sample * (loop ? ramp_[v] : 1.f);
                }
            }
        }
    }

  private:
    static bool decode(const QByteArray &b, std::vector<float> &out) {
        if (b.size() < 44 || !b.startsWith("RIFF") || b.mid(8, 8) != "WAVEfmt ")
            return false;
        auto word = [&](int n) { return qFromLittleEndian<quint16>(b.constData() + n); };
        auto dword = [&](int n) { return qFromLittleEndian<quint32>(b.constData() + n); };
        if (word(20) != 1 || word(22) != 2 || dword(24) != 48000 || word(34) != 24)
            return false;
        int start = 12;
        while (start + 8 <= b.size()) {
            auto size = dword(start + 4);
            if (size > b.size() - start - 8)
                return false;
            if (b.mid(start, 4) == "data") {
                if (!size || size % 6)
                    return false;
                auto bytes = reinterpret_cast<const unsigned char *>(b.constData() + start + 8);
                out.reserve(size / 3);
                for (unsigned j = 0; j < size; j += 3) {
                    const int n = bytes[j] | (bytes[j + 1] << 8) | (bytes[j + 2] << 16);
                    out.push_back(((n ^ 0x800000) - 0x800000) / 8388608.f);
                }
                return true;
            }
            start += 8 + size + (size & 1);
        }
        return false;
    }
    std::array<std::vector<float>, NSounds> audio_;
    size_t pos_[NSounds] = {}, tail_[NSounds] = {};
    float ramp_[NSounds] = {};
    std::atomic_uint triggers_ = 0, loops_ = 0;
};
} // namespace silver
