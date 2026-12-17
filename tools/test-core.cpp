#include "foley.h"
#include "meter.h"
#include "motion.h"
#include "players.h"

#include <QCoreApplication>
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <limits>
#include <memory>
#include <vector>

using namespace silver;
namespace {
void check(bool ok, const char *message) {
    if (ok)
        return;
    std::fprintf(stderr, "FAIL %s\n", message);
    std::exit(1);
}

bool near(double a, double b, double eps = 1.e-6) {
    return std::abs(a - b) < eps;
}

void levels() {
    auto integrator = std::make_unique<Integrator>();
    for (const unsigned rate : {44100u, 48000u, 96000u, 192000u, 384000u}) {
        const auto n = rate * 3 / 10;
        std::vector<float> l(n, -.5f), r(n, .125f), zero(n);
        auto s = integrator->process(l.data(), r.data(), n / 2, rate, 1);
        check(near(s.rms[0], .5 / std::sqrt(2.)) && near(s.rms[1], .125 / std::sqrt(2.)),
              "150 ms RMS and rate reset");
        check(s.peak[0] == .5f && s.peak[1] == .125f, "independent absolute peaks");
        s = integrator->process(l.data(), r.data(), n / 2, rate, 1);
        check(near(s.rms[0], .5) && near(s.rms[1], .125), "300 ms RMS");
        s = integrator->process(zero.data(), zero.data(), n - 1, rate, 1);
        check(near(s.rms[0], .5 / std::sqrt(n)) && !s.peak[0], "last nonzero frame");
        s = integrator->process(zero.data(), zero.data(), 1, rate, 1);
        check(!s.rms[0] && !s.rms[1], "exact 300 ms drop");
        integrator->process(l.data(), r.data(), n, rate, 1);
        s = integrator->process(zero.data(), zero.data(), 1, rate, 2);
        check(!s.rms[0] && !s.rms[1], "discard stale epochs");
        l[0] = std::numeric_limits<float>::infinity();
        r[0] = std::numeric_limits<float>::quiet_NaN();
        r[1] = -1.04f;
        s = integrator->process(l.data(), r.data(), 2, rate, 2);
        check(std::isfinite(s.rms[0]) && std::isfinite(s.rms[1]) && s.peak[0] == .5f && s.peak[1] > 1.f,
              "ignore nonfinite samples, preserve overload");
        s = integrator->process(nullptr, r.data(), 2, rate, 2);
        check(!s.rms[0] && !s.rms[1], "missing input");
    }
}

Motion calibrated(const QString &directory) {
    QFile file(directory + "/assets/anchors.json");
    check(file.open(QIODevice::ReadOnly), "load production camera");
    auto doc = QJsonDocument::fromJson(file.readAll()).object();
    const double w = doc["size"].toArray()[0].toDouble();
    auto reel = doc["reels"].toObject()["L"].toObject();
    Motion m;
    m.core = w * reel["core"].toDouble();
    m.full = w * reel["full"].toDouble();
    check(m.core > 0 && m.full > m.core, "load winding radii");
    return m;
}

void mechanics(const QString &directory) {
    auto m = calibrated(directory);
    const auto area = m.full * m.full + m.core * m.core;
    double level[] = {.7, .22};
    bool clip[] = {true, false};
    auto tick = [&](double pos, double speed, int steps = 1) {
        while (steps-- > 0) {
            m.advance(1. / 60, pos, speed, level, clip);
            check(near(m.radius(0) * m.radius(0) + m.radius(1) * m.radius(1), area),
                  "winding area conservation");
        }
    };
    check(near(m.radius(0), m.full) && near(m.radius(1), m.core), "leaders at start");
    tick(0, 1);
    check(m.speed[0].position < 0 && m.speed[0].position > -10, "spin-up inertia");
    check(m.hold[0] > .8 && m.hold[1] == 0, "independent clipping");
    clip[0] = false;
    tick(0, 1, 30);
    check(m.hold[0] > .3 && m.hold[1] == 0, "peak hold across presentation frames");
    tick(0, 1, 90);
    check(!m.hold[0], "peak release");
    check(near(m.needle[0].position, .7) && near(m.needle[1].position, .22), "needle settling");
    check(near(m.speed[0].position * m.radius(0), m.speed[1].position * m.radius(1), .001),
          "matched tangential velocities");
    const double playing = m.speed[0].position;
    double overshoot = 0;
    for (int i = 0; i < 120; i++) {
        tick(0, 0);
        overshoot = std::max(overshoot, m.speed[0].position);
    }
    check(overshoot > 1 && overshoot < -playing * .12 && m.speed[0].position == 0, "brake and settle");
    tick(0, 6.5, 120);
    check(near(m.speed[0].position, playing * 6.5, .01), "fast-forward");
    tick(0, -6.5, 120);
    check(near(m.speed[0].position, -playing * 6.5, .01), "rewind");
    tick(1, 1);
    check(m.radius(0) < m.full && m.radius(0) > m.core, "smooth seeking");
    tick(1, 1, 180);
    check(near(m.radius(0), m.core) && near(m.radius(1), m.full), "leaders at end");
    auto n = m;
    for (int i = 0; i < 120; ++i)
        n.advance(1. / 120, .4, 1, level, clip);
    tick(.4, 1, 60);
    for (int i = 0; i < 2; ++i)
        check(near(m.angle[i], n.angle[i]), "transport independent of frame frequency");
}

void foley(const QString &directory) {
    Foley mixer(directory + "/audio");
    std::array<float, 512> out;
    auto render = [&](int count) {
        float peak = 0;
        for (int block = 0; block < count; block++) {
            mixer.mix(out.data(), out.size() / 2);
            for (auto sample : out) {
                check(std::isfinite(sample) && std::abs(sample) < 1, "mixer headroom");
                peak = std::max(peak, std::abs(sample));
            }
        }
        return peak;
    };
    check(render(32) == 0, "Foley idle silence");
    for (auto sound : {PlaySolenoid, StopBrake, Button, Toggle, Detent}) {
        mixer.trigger(sound);
        check(render(200) > .01 && render(5) == 0, "one-shot playback and silence");
    }
    mixer.loops(true, false);
    check(render(400) > .01, "winding loop");
    mixer.loops(false, true);
    render(24);
    check(render(400) > .0001, "optional hiss");
    mixer.loops(true, true);
    for (int i = 0; i < 50; i++) {
        for (auto s : {PlaySolenoid, StopBrake, Button, Toggle, Detent})
            mixer.trigger(s);
        render(2);
    }
    mixer.loops(false, false);
    render(200);
    check(render(2) == 0, "tails terminate");
}
} // namespace

int main(int argc, char **argv) {
    QCoreApplication app(argc, argv);
    check(argc == 2, "expected repository directory");
    levels();
    mechanics(QString::fromLocal8Bit(argv[1]));
    foley(QString::fromLocal8Bit(argv[1]));
    Player player;
    player.position = 5;
    player.duration = 6;
    player.sampleTime = 500;
    player.rate = 1.25;
    check(near(player.at(1000), 5), "stopped clock");
    player.status = "play";
    check(near(player.at(1000), 5.625) && near(player.at(2700), 6), "rate and duration");
    std::puts("RMS, peak, motion, playback clock and Foley passed");
}
