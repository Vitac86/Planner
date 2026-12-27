import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import "../theme"

ColumnLayout {
    id: picker
    property var availableTags: []
    property var selectedIds: []
    property string validationError: ""
    readonly property bool pickerOpen: existingCombo.popup.visible
    readonly property var choices: availableTags.filter(tag => !contains(tag.id))
    signal createRequested(string name)

    spacing: Theme.spacingSm

    function reset(ids) {
        selectedIds = ids ? Array.prototype.slice.call(ids) : []
        validationError = ""
        newTagField.text = ""
    }
    function contains(tagId) {
        return selectedIds.indexOf(Number(tagId)) >= 0
    }
    function add(tagId) {
        tagId = Number(tagId)
        if (contains(tagId)) return
        validationError = ""
        var next = selectedIds.slice()
        next.push(tagId)
        selectedIds = next
    }
    function remove(tagId) {
        tagId = Number(tagId)
        var next = []
        for (var i = 0; i < selectedIds.length; i++)
            if (Number(selectedIds[i]) !== tagId) next.push(Number(selectedIds[i]))
        selectedIds = next
    }
    function tagForId(tagId) {
        for (var i = 0; i < availableTags.length; i++)
            if (Number(availableTags[i].id) === Number(tagId)) return availableTags[i]
        return null
    }
    function handleCreated(result) {
        if (result && result.ok) {
            validationError = ""
            add(result.id)
            newTagField.text = ""
        } else {
            validationError = result && result.error ? result.error : "Не удалось создать тег."
        }
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: Theme.spacingSm

        Label {
            text: "Теги"
            font.pixelSize: Theme.fontCaption + 1
            font.family: Theme.fontFamily
            font.weight: Font.Medium
            color: Theme.textSecondary
            Layout.preferredWidth: 100
            ToolTip.visible: hover.hovered
            ToolTip.text: "Теги остаются в Planner и не отправляются в Google Calendar."
            HoverHandler { id: hover }
        }

        AppComboBox {
            id: existingCombo
            objectName: "availableTagPicker"
            visible: picker.choices.length > 0
            Layout.preferredWidth: 180
            implicitHeight: 36
            model: picker.choices
            textRole: "name"
            displayText: "Выбрать тег"
            font.pixelSize: Theme.fontBody
            font.family: Theme.fontFamily
            leftPadding: 12
            Accessible.name: "Выбрать существующий тег"
            onActivated: index => {
                var item = picker.choices[index]
                if (item) picker.add(item.id)
            }
        }
        AppTextField {
            id: newTagField
            objectName: "newTagName"
            Layout.fillWidth: true
            placeholderText: "Новый тег · Enter"
            Accessible.name: "Название нового тега"
            rightPadding: 36
            onTextEdited: picker.validationError = ""
            onAccepted: if (text.trim().length > 0) picker.createRequested(text)
            IconButton {
                iconName: "plus"
                glyphColor: Theme.accent
                tip: "Создать и добавить тег (Enter)"
                anchors.right: parent.right
                anchors.rightMargin: 3
                anchors.verticalCenter: parent.verticalCenter
                enabled: newTagField.text.trim().length > 0
                onClicked: picker.createRequested(newTagField.text)
            }
        }
    }

    Flow {
        Layout.fillWidth: true
        Layout.leftMargin: 100 + Theme.spacingSm
        spacing: Theme.spacingXs
        visible: picker.selectedIds.length > 0
        Repeater {
            model: picker.selectedIds
            delegate: TagChip {
                required property var modelData
                readonly property var tagData: picker.tagForId(modelData)
                // A tag deleted while a draft was closed must remain removable.
                name: tagData ? tagData.name : "Удалённый тег"
                removable: true
                onRemoveRequested: picker.remove(modelData)
            }
        }
    }

    Label {
        visible: picker.validationError.length > 0
        text: picker.validationError
        color: Theme.danger
        font.pixelSize: Theme.fontCaption
        font.family: Theme.fontFamily
        wrapMode: Text.WordWrap
        Layout.fillWidth: true
        Accessible.role: Accessible.AlertMessage
    }
}
