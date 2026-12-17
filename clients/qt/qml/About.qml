import QtQuick
import QtQuick.Layouts

ScreenPage {
    title: "О приложении"
    Card {
        pad: 20; gap: 10
        Image { source: "qrc:/ui/mark.svg"; sourceSize: Qt.size(128,128); Layout.preferredWidth: 64; Layout.preferredHeight: 64; mipmap: true }
        Txt { text: "DemenziaVPN"; size: 23; weight: Font.DemiBold; Layout.fillWidth: true }
        Txt { text: "Qt Quick  ·  Linux ARM64  ·  GPLv3"; color: Theme.muted; Layout.fillWidth: true; size: 14 }
        Txt { text: "Собственный сервер, четыре профиля и правила для каждого устройства."; Layout.fillWidth: true; size: 15 }
    }
    Section { text: "Профили" }
    Card {
        Repeater {
            model: vpn.info.available
            RowItem { required property var modelData; text: modelData.title; hint: modelData.hint; trailing: ""; glyph: "key-round"; onClicked: Nav.message(modelData.cipher, false) }
        }
    }
    Section { text: "Открытые компоненты" }
    Card {
        RowItem { text: "GeoSite"; hint: vpn.info.geoVersion; glyph: "globe"; trailing: "external-link"; onClicked: vpn.run("link",{id:"geosite"}) }
        Divider {}
        RowItem { text: "AdGuard Home"; hint: "Списки DNS-фильтрации"; glyph: "shield-check"; trailing: "external-link"; onClicked: vpn.run("link",{id:"lists"}) }
    }
    Txt { text: "PySide6 и Qt 6.11.3, OpenSSL, gost-engine, RE2, dnspython, idna, Lucide и Onest. Уведомления о лицензиях находятся в каталоге установки."; color: Theme.muted; size: 13; Layout.fillWidth: true }
}
