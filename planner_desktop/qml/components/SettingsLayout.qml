import QtQuick
import QtQuick.Controls
import QtQuick.Controls.Basic as Basic
import QtQuick.Layouts

import "../theme"

// Заголовок и вкладки остаются на месте при прокрутке длинного списка.
Page {
    id: layout

    enum Section { General, Tasks, Sync, Series, Data }
    default property alias sections: scroll.contentData
    readonly property int section: tabs.currentIndex
    readonly property bool compact: width < 700
    readonly property real columnWidth: Math.min(920, width - (compact ? 32 : 48))
    property bool syncAlert: false
    property bool seriesAlert: false

    function showSection(index, target) {
        jump.stop()
        tabs.setCurrentIndex(index)
        scroll.contentItem.contentY = 0
        jump.target = target || null
        if (jump.target)
            jump.restart()
    }

    // При смене вкладки прежняя высота ScrollView может сохраняться
    // до следующей раскладки. Сдвигаем экран только после того, как
    // целевая панель попала в рассчитанный диапазон прокрутки.
    Timer {
        id: jump
        property Item target
        interval: 40
        onTriggered: {
            if (target && target.visible) {
                if (target.y + target.height > scroll.contentHeight + 1)
                    return
                const top = target.y - Theme.spacingLg
                const bottom = scroll.contentHeight - scroll.availableHeight
                scroll.contentItem.contentY = Math.max(0, Math.min(top, bottom))
            }
            target = null
        }
    }
    Connections {
        target: jump.target
        function onYChanged() { jump.restart() }
        function onHeightChanged() { jump.restart() }
    }

    background: null
    header: Item {
        implicitHeight: heading.implicitHeight + (layout.compact ? 12 : 24)

        ColumnLayout {
            id: heading
            width: layout.columnWidth
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.bottom: parent.bottom
            spacing: Theme.spacingSm

            PageHeader {
                title: "Настройки"
                Layout.fillWidth: true
            }

            Basic.TabBar {
                id: tabs
                objectName: "settingsTabs"
                Layout.fillWidth: true
                implicitHeight: 44
                spacing: 0
                background: Rectangle {
                    anchors.bottom: parent.bottom
                    height: 1
                    color: Theme.borderStrong
                }
                onCurrentIndexChanged: {
                    if (jump) jump.target = null
                    if (scroll && scroll.contentItem) scroll.contentItem.contentY = 0
                }

                component SectionTab: Basic.TabButton {
                    id: tab
                    property bool alert: false
                    property string compactTitle: text
                    property string iconName
                    implicitHeight: 44
                    width: Math.max(0, (tabs.width - tabs.spacing * (tabs.count - 1)) / tabs.count)
                    Accessible.name: text + (alert ? ". Требует внимания" : "")
                    hoverEnabled: true
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                    background: Rectangle {
                        color: tab.hovered || tab.visualFocus ? Theme.surfaceHover : "transparent"
                        radius: Theme.radiusSmall
                        border.color: tab.visualFocus ? Theme.focusRing : "transparent"
                        border.width: 2
                        Rectangle {
                            visible: tab.checked
                            anchors.bottom: parent.bottom
                            width: parent.width
                            height: 2
                            color: Theme.accent
                        }
                    }
                    contentItem: Item {
                        Row {
                            anchors.centerIn: parent
                            spacing: 6
                            AppIcon {
                                visible: tabs.width >= 820
                                anchors.verticalCenter: parent.verticalCenter
                                name: tab.iconName
                                size: 17
                                color: title.color
                            }
                            Label {
                                id: title
                                anchors.verticalCenter: parent.verticalCenter
                                text: tabs.width < 690 ? tab.compactTitle : tab.text
                                font.family: Theme.fontFamily
                                font.pixelSize: tabs.width < 690 ? Theme.fontCaption : Theme.fontBody
                                font.weight: tab.checked ? Font.DemiBold : Font.Medium
                                color: tab.checked ? Theme.accent : Theme.textSecondary
                            }
                            Rectangle {
                                visible: tab.alert
                                anchors.verticalCenter: parent.verticalCenter
                                width: 7
                                height: width
                                radius: width / 2
                                color: Theme.danger
                            }
                        }
                    }
                }

                SectionTab {
                    objectName: "settingsGeneralTab"
                    text: "Общие"
                    iconName: "sliders"
                }
                SectionTab {
                    objectName: "settingsTasksTab"
                    text: "Теги и шаблоны"
                    compactTitle: tabs.width < 550 ? "Задачи" : "Теги и шаблоны"
                    iconName: "template"
                }
                SectionTab {
                    objectName: "settingsSyncTab"
                    text: "Google Calendar"
                    compactTitle: "Google"
                    iconName: "calendar"
                    alert: layout.syncAlert
                }
                SectionTab {
                    objectName: "settingsSeriesTab"
                    text: "Повторы"
                    iconName: "repeat"
                    alert: layout.seriesAlert
                }
                SectionTab {
                    objectName: "settingsDataTab"
                    text: "Данные"
                    iconName: "info"
                }
            }
        }
    }

    contentItem: SettingsScrollView {
        id: scroll
        objectName: "settingsScroll"
        onContentHeightChanged: if (jump.target) jump.restart()
    }
}
