#pragma once
#include "meter.h"
#include <QObject>
#include <memory>

namespace silver {
enum Sound { PlaySolenoid, StopBrake, Button, Toggle, Whine, Detent, Hiss, NSounds };

class Audio final : public QObject {
  public:
    explicit Audio(QString directory, bool muted, QObject *parent = nullptr);
    ~Audio() override;
    void select(const QString &player, qint64 pid);
    void trigger(Sound sound);
    void loops(bool winding, bool hiss);
    Reading read();
    bool online() const;

  private:
    struct Graph;
    std::unique_ptr<Graph> graph_;
    QString directory_, player_;
    qint64 pid_ = 0;
    bool muted_;
    void connectGraph();
};
} // namespace silver
