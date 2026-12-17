#pragma once
#include <QDBusConnection>
#include <QDBusMessage>
#include <QElapsedTimer>
#include <QJsonArray>
#include <QJsonObject>
#include <QLocalSocket>
#include <QMap>
#include <QObject>

namespace silver {

struct Player {
    QString family, owner, api, status = "stop", artist, title;
    qint64 pid = 0;
    double position = 0, duration = 0, volume = 0, rate = 1;
    bool ready = false, pending = false;
    qint64 sampleTime = 0, volumeWrite = -1000;
    double at(qint64 now) const;
};

class Players final : public QObject {
    Q_OBJECT
  public:
    explicit Players(QString socketPath, QObject *parent = nullptr);
    static QString pluginFile();
    QString mode() const { return mode_; }
    Player current() const;
    void setMode(const QString &mode);
    void command(const QString &key, double offset = 0);
    void setVolume(double value);

  private Q_SLOTS:
    void properties(const QDBusMessage &message);
    void nameChanged(const QString &name, const QString &oldOwner, const QString &newOwner);

  private:
    QDBusConnection bus_ = QDBusConnection::sessionBus();
    QMap<QString, Player> endpoints_;
    QElapsedTimer clock_;
    QLocalSocket socket_;
    QString socketPath_, mode_ = "auto", selected_;
    QJsonObject observed_;
    QByteArray pending_;
    void discover();
    void addService(const QString &name, const QString &owner);
    void refresh(const QString &key);
    void choose();
    void observe();
    void readSocket();
    void send(const QJsonArray &args);
};
} // namespace silver
