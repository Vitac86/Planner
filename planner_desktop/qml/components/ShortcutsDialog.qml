import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"

Popup {
    id: help
    parent: Overlay.overlay
    anchors.centerIn: parent
    modal: true
    focus: true
    width: Math.min(parent.width - 48, 510)
    height: Math.min(parent.height - 48, list.implicitHeight + 106)
    padding: Theme.spacingXl
    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 120 } }
    exit: Transition { NumberAnimation { property: "opacity"; from: 1; to: 0; duration: 90 } }
    background: Panel { radius: Theme.radiusLarge }
    contentItem: ColumnLayout {
        spacing: Theme.spacingMd
        RowLayout {
            Label {
                text: "Сочетания клавиш"
                Layout.fillWidth: true
                font.pixelSize: Theme.fontTitle
                font.weight: Font.DemiBold
                color: Theme.textPrimary
            }
            IconButton { iconName: "close"; tip: "Закрыть (Esc)"; onClicked: help.close() }
        }
        ScrollView {
            id: scroll
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            contentWidth: availableWidth
            ColumnLayout {
                id: list
                width: scroll.availableWidth - 10
                spacing: 10
                Repeater {
                    model: [
                        ["Поиск по всем задачам", "Ctrl+F"],
                        ["Быстрое добавление", "Ctrl+K"],
                        ["Новая задача", "Ctrl+N"],
                        ["Задача со временем", "Ctrl+Shift+N"],
                        ["Создать из шаблона", "Ctrl+Alt+N"],
                        ["Сегодня, календарь, история, настройки", "Ctrl+1…4"],
                        ["Выбрать несколько задач", "Ctrl + клик"],
                        ["Выбрать диапазон", "Shift + клик"],
                        ["Открыть выбранную задачу", "Enter"],
                        ["Изменить статус задачи", "Пробел"],
                        ["Дублировать задачу", "Ctrl+D"],
                        ["Сохранить в редакторе", "Ctrl+S"],
                        ["Отменить последнее действие", "Ctrl+Z"],
                        ["Снять выделение или закрыть окно", "Esc"],
                        ["Календарь · предыдущий или следующий день", "←  →"],
                        ["Создать задачу в сетке", "Двойной клик"],
                        ["Выбрать время с шагом 5 минут", "Shift + клик"],
                        ["Календарь · сменить период", "PgUp / PgDn"],
                        ["Календарь · сдвинуть на 15 минут", "Alt+↑ / ↓"],
                        ["Календарь · изменить длительность", "Alt+Shift+↑ / ↓"]
                    ]
                    delegate: RowLayout {
                        required property var modelData
                        Layout.fillWidth: true
                        Label {
                            text: parent.modelData[0]
                            Layout.fillWidth: true
                            wrapMode: Text.WordWrap
                            color: Theme.textSecondary
                            font.pixelSize: Theme.fontBody
                        }
                        Badge { text: parent.modelData[1]; fg: Theme.textPrimary; bg: Theme.surfacePressed }
                    }
                }
            }
        }
    }
}
