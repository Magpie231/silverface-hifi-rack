#pragma once
#include <QFileInfo>
#include <QString>

namespace silver {
// Only a selected MPRIS owner or a verified local socket peer can authorize
// a tap. Titles, media names, node nicknames and substrings are never proof.
inline bool playerProcess(const QString &player, qint64 pid) {
    if (pid <= 0 || (player != "audacious" && player != "mpv"))
        return false;
    const auto path = QFileInfo(QStringLiteral("/proc/%1/exe").arg(pid)).symLinkTarget();
    return QFileInfo(path).fileName() == player;
}
} // namespace silver
