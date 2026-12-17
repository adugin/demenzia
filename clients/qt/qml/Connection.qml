import QtQuick
import QtQuick.Layouts

ScreenPage {
    title: "Безопасность сети"
    Card {
        pad: 17; gap: 11
        RowLayout {
            Glyph { name: "lock-keyhole"; color: Theme.good }
            Txt { text: "Kill Switch включён"; weight: Font.DemiBold; size: 17; Layout.fillWidth: true }
        }
        Txt { text: "При потере туннеля клиент оставит сетевую блокировку активной. Чтобы вернуться к прямому подключению, нажмите «Разблокировать» на главном экране."; color: Theme.muted; Layout.fillWidth: true; size: 14 }
    }
    Section { text: "Исключения" }
    Card {
        RowItem { visible: !!vpn.info.lan; text: vpn.info.lan; hint: "Прямая локальная сеть и SSH"; glyph: "network"; trailing: "lock-keyhole"; onClicked: Nav.tab(1) }
        Divider { visible: !!vpn.info.lan }
        RowItem { text: "Правила маршрутизации"; detail: vpn.info.routing.rules.length + " правил"; glyph: "git-fork"; onClicked: Nav.tab(1) }
        Divider {}
        RowItem { text: "Приложения в обход VPN"; detail: vpn.live.appRouting ? "Активно" : "Неактивно"; glyph: "monitor"; onClicked: Nav.push("Applications") }
    }
    RowItem { text: "Проверить адрес выхода"; glyph: "globe"; onClicked: Nav.push("Diagnostics") }
    Section { text: "Протокол и DNS" }
    Card {
        RowItem { text: vpn.info.protocol.title || "Нет сервера"; hint: vpn.info.protocol.hint || ""; glyph: "key-round"; onClicked: if (vpn.info.node.host) Nav.sheet("protocols"); else Nav.push("Setup") }
        Divider {}
        RowItem { text: "DNS в туннеле"; detail: vpn.info.node.dns || ""; glyph: "globe"; onClicked: if (vpn.info.node.host) Nav.push("Server"); else Nav.push("Setup") }
    }
    Txt { Layout.fillWidth: true; color: Theme.muted; size: 14; text: "Системный DNS идёт через VPN. Внешний IPv6, сторонний DNS по портам 53 и 853 и пересылаемый трафик контейнеров заблокированы на время сеанса. Приложения со своим DoH используют собственный DNS." }
}
