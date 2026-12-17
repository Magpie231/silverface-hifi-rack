#include "rack.h"
#include <QJsonArray>
#include <QJsonDocument>
#include <cmath>

namespace silver {
namespace {
double fraction(double pos, double duration) {
    return duration > 0 ? std::clamp(pos / duration, 0., 1.) : 0.;
}
} // namespace

Rack::Rack(const Options &opt, const QJsonObject &anchors, const QJsonObject &cues) : options_(opt) {
    auto reel = anchors["reels"].toObject()["L"].toObject();
    const auto width = anchors["size"].toArray()[0].toDouble();
    motion_.core = reel["core"].toDouble() * width;
    motion_.full = reel["full"].toDouble() * width;
    if (!opt.diagnostics.isEmpty()) {
        wallClock_.start();
        diagnostics_.setFileName(opt.diagnostics);
        if (!diagnostics_.open(QIODevice::WriteOnly | QIODevice::NewOnly))
            qFatal("Cannot create diagnostics file. Choose an unused path.");
    }
    if (simulation()) {
        readCue(cues[opt.demo ? "playing_audacious" : opt.cue].toObject());
    } else {
        players_ = std::make_unique<Players>(opt.socket);
        audio_ = std::make_unique<Audio>(opt.root + "/audio", opt.mute);
        qInfo("Silverface: mpv-mpris %s; IPC %s",
              Players::pluginFile().isEmpty() ? "not found on disk (still watching D-Bus)" : "detected",
              opt.socket.isEmpty() ? "disabled" : "enabled");
    }
    updateInfo();
}

void Rack::readCue(const QJsonObject &cue) {
    mode_ = cue["source"].toString();
    player_.family = cue["player"].toString();
    if (player_.family == "none")
        player_.family.clear();
    player_.ready = !player_.family.isEmpty();
    player_.artist = cue["artist"].toString();
    player_.title = cue["title"].toString();
    transport_ = player_.status = cue["transport"].toString();
    player_.volume = cue["volume"].toDouble();
    player_.duration = cue["duration"].toDouble();
    position_ = cue["position"].toDouble();
    scroll_ = cue["marquee"].toDouble();
    motion_.tape.position = fraction(position_, player_.duration);
    for (int i = 0; i < 2; i++) {
        motion_.angle[i] = cue["angles"].toArray()[i].toDouble();
        motion_.needle[i].position = cue["levels"].toArray()[i].toDouble();
        motion_.hold[i] = cue["clips"].toArray()[i].toBool() ? .82 : 0.;
    }
}

void Rack::sampleDemo(double levels[], bool peaks[]) {
    // Fixed score for the private recording, stepped by the presentation clock.
    const double t = std::fmod(elapsed_, 11.5);
    transport_ = t < 3.75    ? "play"
                 : t < 4.75  ? "pause"
                 : t < 6.35  ? "ff"
                 : t < 9.85  ? "play"
                 : t < 10.65 ? "stop"
                             : "play";
    if (transport_ == "play") {
        const double beat = std::pow(.5 + .5 * std::sin(t * 11.2), 4);
        levels[0] = .51 + .105 * std::sin(t * 4.7) + .15 * std::cos(t * 9) + .17 * beat;
        levels[1] = .5 + .14 * std::sin(t * 5.4 + .9) + .078 * std::cos(t * 7) + .172 * beat;
        if (t > 7.48 && t < 7.67)
            levels[0] = 1, peaks[0] = true;
        if (t > 7.56 && t < 7.78)
            levels[1] = .975, peaks[1] = true;
    }
}

void Rack::updateInfo() {
    const QString artist = player_.artist, title = player_.title;
    QString track = (artist.isEmpty() ? title : title.isEmpty() ? artist : artist + " — " + title);
    if (track.isEmpty())
        track = player_.ready ? "READY" : "STANDBY";
    QVariantMap info = {{"player", player_.family},     {"source", mode_},
                        {"transport", transport_},      {"pressed", pressed_},
                        {"volume", player_.volume},     {"track", track},
                        {"duration", player_.duration}, {"connected", player_.ready}};
    if (info == state_)
        return;
    if (state_.value("track") != track)
        trackAge_ = 0;
    state_ = std::move(info);
    emit infoChanged();
}

void Rack::frame(double seconds) {
    if (frozen() || seconds <= 0 || !std::isfinite(seconds))
        return;
    const double dt = options_.fixedStep ? 1. / 60. : std::min(seconds, .2);
    elapsed_ += dt;
    Reading sample;
    double levels[2] = {};
    bool peaks[2] = {};
    if (options_.demo) {
        sampleDemo(levels, peaks);
        if (transport_ == "play")
            position_ += dt;
        if (transport_ == "ff")
            position_ += dt * 14;
        if (position_ >= player_.duration)
            position_ = 0;
    } else {
        const Player previous = player_;
        player_ = players_->current();
        if (previous.pid != player_.pid) {
            for (double &hold : motion_.hold)
                hold = 0;
            if (winding_) {
                winding_ = 0;
                seekUntil_ = 0;
                pressed_.clear();
            }
            audio_->select(player_.family, player_.pid);
        }
        // Scrubbing on the player's own timeline also engages the motors.
        // Compare against elapsed media time to ignore normal playback and
        // small clock corrections. A change of track is a different event.
        if (previous.pid && previous.pid == player_.pid && previous.title == player_.title &&
            previous.artist == player_.artist && previous.duration > 0 &&
            std::abs(player_.duration - previous.duration) < .5 && previous.status != "stop" &&
            player_.status != "stop" && pressed_.isEmpty() && elapsed_ >= seekUntil_) {
            const double drift = player_.position - previous.position -
                                 (previous.status == "play" ? seconds * previous.rate : 0.);
            if (std::abs(drift) > 1.25) {
                winding_ = drift > 0 ? 1 : -1;
                seekUntil_ = elapsed_ + .46;
            }
        }
        if (winding_ && !pressed_.isEmpty() && elapsed_ >= nextSeek_) {
            seek(winding_, 2.5);
            nextSeek_ = elapsed_ + .16;
        }
        if (elapsed_ >= seekUntil_ && pressed_.isEmpty())
            winding_ = 0;
        transport_ = winding_ ? (winding_ > 0 ? "ff" : "rew") : player_.status;
        position_ = player_.position;
        sample = audio_->read();
        if (player_.status == "play" && !winding_) {
            for (int ch = 0; ch < 2; ch++) {
                // -14 dBFS reference at 0 VU. Full travel corresponds to +3.
                levels[ch] = sample.rms[ch] * std::pow(10., 11. / 20.);
                peaks[ch] = sample.peak[ch] >= .9772372f;
            }
        }
        audio_->loops(winding_ != 0, options_.hiss && transport_ == "play");
    }
    const double speed = transport_ == "play"  ? player_.rate
                         : transport_ == "ff"  ? 6.5
                         : transport_ == "rew" ? -6.5
                                               : 0.;
    const double pos = fraction(position_, player_.duration);
    if (first_ && player_.ready) {
        motion_.tape.position = pos;
        first_ = false;
    }
    motion_.advance(dt, pos, speed, levels, peaks);
    if (transport_ == "play")
        trackAge_ += dt;
    scroll_ = std::max(0., trackAge_ - 1.55) * 32;
    updateInfo();
    emit motionChanged();
    log(seconds, sample);
}

void Rack::seek(int dir, double seconds) {
    winding_ = dir;
    seekUntil_ = elapsed_ + .46;
    players_->command(dir == 1 ? "ff" : "rew", dir * seconds);
}
void Rack::press(const QString &key) {
    if (simulation())
        return;
    winding_ = 0;
    pressed_ = key;
    if (key == "rew" || key == "ff") {
        if (!player_.family.isEmpty()) {
            seek(key == "ff" ? 1 : -1, 10.);
            nextSeek_ = elapsed_ + .38;
        }
    } else
        players_->command(key);
    audio_->trigger(key == "play" ? PlaySolenoid : key == "stop" ? StopBrake : Button);
    updateInfo();
}
void Rack::release() {
    if (simulation())
        return;
    pressed_.clear();
    updateInfo();
}
void Rack::select(const QString &mode) {
    if (simulation() || mode_ == mode)
        return;
    players_->setMode(mode);
    mode_ = players_->mode();
    winding_ = 0;
    pressed_.clear();
    audio_->trigger(Toggle);
    updateInfo();
}
void Rack::volume(double value) {
    if (simulation() || !player_.ready || !std::isfinite(value))
        return;
    value = std::clamp(value, 0., 1.);
    if (std::abs(value - player_.volume) < .001)
        return;
    if (std::lround(value * 50) != std::lround(player_.volume * 50) && elapsed_ - lastDetent_ > .052) {
        audio_->trigger(Detent);
        lastDetent_ = elapsed_;
    }
    players_->setVolume(value);
    player_.volume = value;
    updateInfo();
}
void Rack::nudge(double delta) {
    volume(player_.volume + delta);
}

void Rack::log(double dt, const Reading &r) {
    if (!diagnostics_.isOpen())
        return;
    ++frameCount_;
    if (elapsed_ < diagnosticAt_)
        return;
    diagnosticAt_ = elapsed_ + .1;
    QJsonObject line = {{"t", elapsed_},
                        {"frame", int(frameCount_)},
                        {"swaps", int(swaps_.load(std::memory_order_relaxed))},
                        {"wall", wallClock_.nsecsElapsed() / 1.e9},
                        {"dt", dt},
                        {"transport", transport_},
                        {"source", mode_},
                        {"player", player_.family},
                        {"api", player_.api},
                        {"pid", player_.pid},
                        {"volume", player_.volume},
                        {"time", position_},
                        {"duration", player_.duration},
                        {"node", int(r.node)},
                        {"rms", QJsonArray{r.rms[0], r.rms[1]}},
                        {"peak", QJsonArray{r.peak[0], r.peak[1]}},
                        {"held", QJsonArray{peaks().x(), peaks().y()}},
                        {"angles", QJsonArray{angles().x(), angles().y()}},
                        {"levels", QJsonArray{levels().x(), levels().y()}}};
    diagnostics_.write(QJsonDocument(line).toJson(QJsonDocument::Compact) + '\n');
    diagnostics_.flush();
}
} // namespace silver
