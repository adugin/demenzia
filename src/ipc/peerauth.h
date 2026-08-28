#ifndef AMNEZIA_PEERAUTH_H
#define AMNEZIA_PEERAUTH_H

// LOCAL HARDENING (not upstream).
//
// The privileged service exposes its QtRemoteObjects control interface over a
// unix socket created with QLocalServer::WorldAccessOption (mode 0666), and
// upstream performs no check on who connects. Every slot on that interface —
// including "run OpenVPN with this --config" — is therefore callable by any
// local uid, which is a local root escalation.
//
// This gate authenticates the peer with SO_PEERCRED and admits only root and
// members of a dedicated group. It fails closed: anything unexpected is a
// rejection.

#include <QLocalSocket>
#include <QtGlobal>

#if defined(Q_OS_LINUX)
    #include <grp.h>
    #include <pwd.h>
    #include <sys/socket.h>
    #include <sys/types.h>
    #include <unistd.h>
    #include <QDebug>
#endif

namespace amnezia {

// Members of this group may talk to the privileged service. Created at install
// time; the desktop user is added to it.
#define AMNEZIA_IPC_GROUP "amnvpn"

inline bool peerAuthorized(QLocalSocket *socket)
{
#if defined(Q_OS_LINUX)
    if (!socket) {
        return false;
    }

    struct ucred cred;
    socklen_t len = sizeof(cred);
    if (::getsockopt(static_cast<int>(socket->socketDescriptor()), SOL_SOCKET, SO_PEERCRED, &cred, &len) != 0
        || len != sizeof(cred)) {
        qWarning() << "IPC: rejecting peer, SO_PEERCRED unavailable";
        return false;
    }

    if (cred.uid == 0) {
        return true;
    }

    struct passwd pwd;
    struct passwd *pwres = nullptr;
    char pwbuf[4096];
    if (::getpwuid_r(cred.uid, &pwd, pwbuf, sizeof(pwbuf), &pwres) != 0 || pwres == nullptr) {
        qWarning() << "IPC: rejecting peer uid" << cred.uid << "- no passwd entry";
        return false;
    }

    struct group *grp = ::getgrnam(AMNEZIA_IPC_GROUP);
    if (grp == nullptr) {
        qWarning() << "IPC: rejecting peer uid" << cred.uid
                   << "- group " AMNEZIA_IPC_GROUP " does not exist";
        return false;
    }

    int ngroups = 128;
    gid_t groups[128];
    if (::getgrouplist(pwd.pw_name, pwd.pw_gid, groups, &ngroups) < 0) {
        qWarning() << "IPC: rejecting peer uid" << cred.uid << "- too many groups";
        return false;
    }
    for (int i = 0; i < ngroups; ++i) {
        if (groups[i] == grp->gr_gid) {
            return true;
        }
    }

    qWarning() << "IPC: rejecting unauthorized peer uid" << cred.uid << "pid" << cred.pid;
    return false;
#else
    Q_UNUSED(socket)
    return true;
#endif
}

// Drops a connection that failed the check.
inline void rejectPeer(QLocalSocket *socket)
{
    if (!socket) {
        return;
    }
    socket->abort();
    socket->deleteLater();
}

} // namespace amnezia

#endif // AMNEZIA_PEERAUTH_H
