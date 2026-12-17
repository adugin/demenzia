import QtQuick
import QtQuick.Layouts

ColumnLayout {
    id: root
    property bool remember: false
    property string action: "remote"
    function execute(request, profiles) {
        let payload = {request:request, password:secret.text,remember:remember}
        if (profiles && profiles.length) payload.profiles = profiles
        vpn.run(action,payload)
        secret.clear()
    }
    Layout.fillWidth: true
    spacing: 9
    Txt {
        Layout.fillWidth: true; color: Theme.muted; size: 13
        text: vpn.info.session ? "Пароль доступен в памяти до выхода из раздела или трёх минут бездействия."
              : "Для управления VPS введите пароль. Оставьте поле пустым для входа по SSH-ключу."
    }
    Password { id: secret; visible: !vpn.info.session; enabled: !vpn.live.busy }
    RowItem {
        visible: !vpn.info.session; toggle: true; value: root.remember
        text: "Запомнить на 3 минуты"; glyph: "clock"
        onClicked: root.remember = !root.remember
    }
    UiButton {
        text: "Забыть пароль"; kind: "secondary"; visible: vpn.info.session
        Layout.fillWidth: true; onClicked: vpn.clearSession()
    }
    Txt {
        text: vpn.live.locked ? "Для управления сервером отключите VPN на этом устройстве." : vpn.live.note
        visible: !!text; Layout.fillWidth: true; size: 13; color: Theme.accent
    }
    Component.onDestruction: if (typeof vpn !== "undefined" && vpn) vpn.clearSession()
}
