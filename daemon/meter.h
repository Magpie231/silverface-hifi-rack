#pragma once

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>

namespace silver {
struct Reading {
    float rms[2] = {}, peak[2] = {};
    std::uint32_t node = 0;
};

// One slot per sample frame. Preallocated for 384 kHz, no allocation or
// locks in the PipeWire process callback. The old source's history becomes
// inaccessible immediately when the epoch changes.
class Integrator {
  public:
    Reading process(const float *left, const float *right, unsigned n, unsigned rate,
                    std::uint64_t epoch) noexcept {
        Reading out;
        if (!rate || rate > 384000 || !left || !right)
            return out;
        const unsigned length = rate * 3 / 10;
        if (!length)
            return out;
        if (epoch_ != epoch || length_ != length) {
            epoch_ = epoch;
            length_ = length;
            cursor_ = count_ = 0;
            sum_[0] = sum_[1] = 0;
        }
        for (unsigned i = 0; i != n; ++i) {
            auto &frame = energy_[cursor_];
            for (int ch = 0; ch != 2; ++ch) {
                const float sample = (ch ? right : left)[i];
                const float magnitude = std::isfinite(sample) ? std::abs(sample) : 0.f;
                out.peak[ch] = std::max(out.peak[ch], magnitude);
                if (count_ == length)
                    sum_[ch] -= frame[ch];
                frame[ch] = magnitude * magnitude;
                sum_[ch] += frame[ch];
            }
            if (count_ < length)
                ++count_;
            if (++cursor_ == length)
                cursor_ = 0;
        }
        for (int ch = 0; ch != 2; ++ch)
            out.rms[ch] = float(std::sqrt(std::max(0., sum_[ch]) / length));
        return out;
    }

  private:
    float energy_[384000 * 3 / 10][2] = {};
    double sum_[2] = {};
    unsigned cursor_ = 0, count_ = 0, length_ = 0;
    std::uint64_t epoch_ = 0;
};
} // namespace silver
