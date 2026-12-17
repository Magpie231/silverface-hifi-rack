#pragma once
#include <algorithm>
#include <cmath>
#include <numbers>

namespace silver {
// Damped mass, short fixed substeps. All rates are per second.
struct Spring {
    double position = 0, velocity = 0;
    void step(double dt, double target, double frequency, double damping) {
        velocity +=
            (frequency * frequency * (target - position) - 2 * damping * frequency * velocity) * dt;
        position += velocity * dt;
    }
};
struct Motion {
    double core = 0, full = 0, angle[2] = {0, 49};
    Spring speed[2], needle[2], tape;
    double hold[2] = {}, shimmer = 0;
    double radius(int side) const {
        const double f = std::clamp(tape.position, 0., 1.);
        return std::sqrt(core * core + (full * full - core * core) * (side ? f : 1 - f));
    }
    void advance(double dt, double progress, double transport, const double levels[2],
                 const bool peaks[2]) {
        if (dt <= 0 || full <= core || core <= 0)
            return;
        dt = std::min(.2, dt);
        const int count = std::max(1, int(std::ceil(dt * 480)));
        const double h = dt / count;
        shimmer = std::fmod(shimmer + dt * .39, 2 * std::numbers::pi);
        // 10.5-inch flange and 19 cm/s normal tape speed. In screen
        // coordinates both reels turn counterclockwise for forward tape.
        const double feed = transport * full * (190. / 122.);
        for (int j = 0; j < count; j++) {
            tape.step(h, progress, 13, 1);
            for (int i = 0; i < 2; i++) {
                const bool braking = std::abs(transport) < .001;
                const double target = -feed * 180 / (std::numbers::pi * radius(i));
                speed[i].step(h, target, braking ? 15 : 11.2, braking ? .61 : .85);
                if (braking && std::abs(speed[i].position) < .008 && std::abs(speed[i].velocity) < .07)
                    speed[i] = {};
                angle[i] = std::remainder(angle[i] + speed[i].position * h, 360.);
                // The 300 ms energy window is followed by the much faster
                // moving coil and return spring, with mechanical end stops.
                needle[i].step(h, std::clamp(levels[i], 0., 1.), 62, .72);
                needle[i].position = std::clamp(needle[i].position, 0., 1.);
            }
        }
        for (int i = 0; i < 2; i++)
            hold[i] = peaks[i] ? .82 : std::max(0., hold[i] - dt);
    }
};
} // namespace silver
