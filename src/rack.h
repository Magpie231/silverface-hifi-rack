#pragma once
#include "audio.h"
#include "motion.h"
#include "players.h"
#include <QElapsedTimer>
#include <QFile>
#include <QJsonObject>
#include <QPointF>
#include <QVariantMap>
#include <atomic>

namespace silver {
struct Options {
    QString root, output, socket, cue, snapshot, diagnostics;
    bool demo = false, fixedStep = false, mute = false, hiss = false, windowed = false;
};
class Rack final : public QObject {
    Q_OBJECT
    Q_PROPERTY(QVariantMap info READ info NOTIFY infoChanged)
    Q_PROPERTY(QPointF angles READ angles NOTIFY motionChanged)
    Q_PROPERTY(QPointF radii READ radii NOTIFY motionChanged)
    Q_PROPERTY(QPointF levels READ levels NOTIFY motionChanged)
    Q_PROPERTY(QPointF peaks READ peaks NOTIFY motionChanged)
    Q_PROPERTY(double progress READ progress NOTIFY motionChanged)
    Q_PROPERTY(double shimmer READ shimmer NOTIFY motionChanged)
    Q_PROPERTY(double marquee READ marquee NOTIFY motionChanged)
    Q_PROPERTY(double time READ time NOTIFY motionChanged)
    Q_PROPERTY(bool frozen READ frozen CONSTANT)
    Q_PROPERTY(bool simulation READ simulation CONSTANT)
  public:
    Rack(const Options &, const QJsonObject &anchors, const QJsonObject &cues);
    QVariantMap info() const { return state_; }
    QPointF angles() const { return {motion_.angle[0], motion_.angle[1]}; }
    QPointF radii() const { return {motion_.radius(0), motion_.radius(1)}; }
    QPointF levels() const { return {motion_.needle[0].position, motion_.needle[1].position}; }
    QPointF peaks() const { return {motion_.hold[0] > 0 ? 1. : 0., motion_.hold[1] > 0 ? 1. : 0.}; }
    double progress() const { return std::clamp(motion_.tape.position, 0., 1.); }
    double shimmer() const { return motion_.shimmer; }
    double marquee() const { return scroll_; }
    double time() const { return position_; }
    bool frozen() const { return !options_.cue.isEmpty() && !options_.demo; }
    bool simulation() const { return frozen() || options_.demo; }
    void frameSwapped() noexcept { swaps_.fetch_add(1, std::memory_order_relaxed); }
    Q_INVOKABLE void frame(double dt);
    Q_INVOKABLE void press(const QString &key);
    Q_INVOKABLE void release();
    Q_INVOKABLE void select(const QString &mode);
    Q_INVOKABLE void volume(double value);
    Q_INVOKABLE void nudge(double delta);
  Q_SIGNALS:
    void infoChanged();
    void motionChanged();

  private:
    Options options_;
    std::unique_ptr<Players> players_;
    std::unique_ptr<Audio> audio_;
    Motion motion_;
    QVariantMap state_;
    Player player_;
    QString mode_ = "auto", pressed_, transport_ = "stop";
    double elapsed_ = 0, position_ = 0, trackAge_ = 0, scroll_ = 0, seekUntil_ = 0;
    double nextSeek_ = 0, lastDetent_ = -1, diagnosticAt_ = 0;
    int winding_ = 0;
    bool first_ = true;
    QFile diagnostics_;
    QElapsedTimer wallClock_;
    std::atomic_uint swaps_ = 0;
    unsigned frameCount_ = 0;
    void updateInfo();
    void readCue(const QJsonObject &cue);
    void sampleDemo(double levels[], bool peaks[]);
    void seek(int dir, double offset);
    void log(double dt, const Reading &reading);
};
} // namespace silver
