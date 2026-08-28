// Writes AmneziaVPN settings from a backup-format JSON file, using Qt's own
// QSettings so the on-disk encoding is byte-for-byte what the client itself
// would produce. Mirrors SecureQSettings::restoreAppConfig, with explicit type
// mapping so ints stay ints and serversList stays a QByteArray.
//
// The Linux build of SecureQSettings does not encrypt (encryptionRequired()
// returns false there), so values are written in the clear, exactly as the
// client stores them.

#include <QCoreApplication>
#include <QFile>
#include <QJsonDocument>
#include <QJsonArray>
#include <QJsonObject>
#include <QJsonValue>
#include <QSettings>
#include <QTextStream>
#include <QVariant>

int main(int argc, char *argv[])
{
    QCoreApplication app(argc, argv);
    QTextStream out(stdout);

    if (argc < 2) {
        out << "usage: settings-writer <backup.json> [--dry-run]\n";
        return 2;
    }
    const bool dryRun = (argc > 2 && QString(argv[2]) == "--dry-run");

    QFile f(argv[1]);
    if (!f.open(QIODevice::ReadOnly)) {
        out << "cannot open " << argv[1] << "\n";
        return 1;
    }
    QJsonParseError err;
    const QJsonDocument doc = QJsonDocument::fromJson(f.readAll(), &err);
    f.close();
    if (doc.isNull() || !doc.isObject()) {
        out << "bad JSON: " << err.errorString() << "\n";
        return 1;
    }
    const QJsonObject cfg = doc.object();

    // Keys whose native type is QByteArray rather than QString.
    const QStringList byteArrayKeys { "Servers/serversList" };
    // Keys whose native type is int.
    const QStringList intKeys { "Conf/routeMode", "Conf/appsRouteMode", "Servers/defaultServerIndex" };

    QSettings settings("AmneziaVPN.ORG", "AmneziaVPN");

    for (const QString &key : cfg.keys()) {
        if (key == "Conf/installationUuid") {
            continue; // never carried across installs
        }
        const QJsonValue jv = cfg.value(key);
        QVariant v;

        if (byteArrayKeys.contains(key)) {
            v = QVariant(jv.toString().toUtf8());
        } else if (intKeys.contains(key)) {
            v = QVariant(jv.toInt());
        } else if (jv.isBool()) {
            v = QVariant(jv.toBool());
        } else if (jv.isDouble()) {
            v = QVariant(jv.toInt());
        } else if (jv.isObject()) {
            v = jv.toObject().toVariantMap();
        } else if (jv.isArray()) {
            v = jv.toArray().toVariantList();
        } else {
            v = QVariant(jv.toString());
        }

        out << (dryRun ? "would set " : "set ") << key
            << "  [" << v.typeName() << "]";
        if (v.typeId() == QMetaType::QVariantMap) {
            out << " (" << v.toMap().size() << " entries)";
        } else if (v.typeId() == QMetaType::QByteArray) {
            out << " (" << v.toByteArray().size() << " bytes)";
        } else if (v.typeId() != QMetaType::QString || v.toString().size() < 40) {
            out << " = " << v.toString();
        }
        out << "\n";

        if (!dryRun) {
            settings.setValue(key, v);
        }
    }

    if (!dryRun) {
        settings.sync();
        if (settings.status() != QSettings::NoError) {
            out << "QSettings error: " << settings.status() << "\n";
            return 1;
        }
        out << "written to " << settings.fileName() << "\n";
    }
    return 0;
}
