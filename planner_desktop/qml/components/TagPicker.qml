import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import "../theme"

ColumnLayout {
    id: picker
    property var availableTags: []
    property var selectedIds: []
    property string validationError: ""
    readonly property var registry: typeof settingsVm !== "undefined" ? settingsVm : null
    property int editingId: -1
    readonly property bool editing: editingId >= 0
    readonly property bool pickerOpen: existingCombo.popup.visible || editing
    readonly property bool full: selectedIds.length >= 10
    readonly property var choices: availableTags.filter(tag => !contains(tag.id))
    signal createRequested(string name)

    spacing: Theme.spacingSm

    function focusTags() {
        if (editing) renameInput.forceActiveFocus()
        else if (existingCombo.visible) existingCombo.forceActiveFocus()
        else if (!full) newTagField.forceActiveFocus()
        else picker.forceActiveFocus()
    }
    function finishInput() {
        if (editing) {
            validationError = "Сначала подтвердите или отмените переименование."
            renameInput.forceActiveFocus()
            return false
        }
        if (!newTagField.text.trim().length) return true
        if (full) {
            validationError = "Уже выбрано 10 тегов. Уберите один из них или очистите поле."
            newTagField.forceActiveFocus()
            return false
        }
        picker.createRequested(newTagField.text)
        if (validationError) newTagField.forceActiveFocus()
        return !validationError
    }

    function reset(ids) {
        editingId = -1
        selectedIds = ids ? Array.prototype.slice.call(ids) : []
        validationError = ""
        newTagField.text = ""
    }
    function contains(tagId) {
        return selectedIds.indexOf(Number(tagId)) >= 0
    }
    function add(tagId) {
        tagId = Number(tagId)
        if (contains(tagId) || full) return
        validationError = ""
        var next = selectedIds.slice()
        next.push(tagId)
        selectedIds = next
    }
    function remove(tagId) {
        tagId = Number(tagId)
        if (editingId === tagId) cancelRename()
        validationError = ""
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

    function startRename(tag) {
        if (!registry || !tag) return
        editingId = tag.id
        renameInput.text = tag.name
        validationError = ""
        renameInput.forceActiveFocus()
        renameInput.selectAll()
    }
    function cancelRename() {
        editingId = -1
        validationError = ""
        newTagField.forceActiveFocus()
    }
    function saveRename() {
        if (!editing || !renameInput.text.trim() || !registry) return
        if (registry.renameTag(editingId, renameInput.text)) cancelRename()
        else {
            validationError = registry.tagError
            registry.clearTagError()
            renameInput.forceActiveFocus()
        }
    }

    RowLayout {
        visible: !picker.editing
        Layout.fillWidth: true
        spacing: Theme.spacingSm

        Label {
            text: "Теги"
            font.pixelSize: Theme.fontCaption + 1
            font.family: Theme.fontFamily
            font.weight: Font.Medium
            color: Theme.textSecondary
            Layout.preferredWidth: 50
            ToolTip.visible: hover.hovered
            ToolTip.text: "Теги остаются в Planner и не отправляются в Google Calendar."
            HoverHandler { id: hover }
        }

        AppComboBox {
            id: existingCombo
            objectName: "availableTagPicker"
            visible: !picker.full && picker.choices.length > 0
            Layout.preferredWidth: picker.width < 550 ? 145 : 174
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
            enabled: !picker.full || text.length > 0
            Layout.minimumWidth: 95
            placeholderText: picker.full ? "Выбрано 10 тегов" :
                             width > 200 ? "Новый тег · Enter" : "Новый тег"
            Accessible.name: "Название нового тега"
            rightPadding: 36
            onTextEdited: picker.validationError = ""
            onAccepted: if (!picker.full && text.trim().length > 0) picker.createRequested(text)
            IconButton {
                iconName: "plus"
                glyphColor: Theme.accent
                tip: "Создать и добавить тег (Enter)"
                anchors.right: parent.right
                anchors.rightMargin: 3
                anchors.verticalCenter: parent.verticalCenter
                enabled: !picker.full && newTagField.text.trim().length > 0
                onClicked: picker.createRequested(newTagField.text)
            }
        }
    }

    ColumnLayout {
        visible: picker.editing
        Layout.fillWidth: true
        spacing: Theme.spacingXs
        Label {
            text: "Название изменится во всех задачах, сериях и шаблонах с этим тегом."
            color: Theme.textSecondary
            font.pixelSize: Theme.fontCaption
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.spacingSm
            AppTextField {
                id: renameInput
                objectName: "renameTagInput"
                Layout.fillWidth: true
                Layout.minimumWidth: 90
                Accessible.name: "Новое название тега"
                onTextEdited: picker.validationError = ""
                onAccepted: picker.saveRename()
                Keys.onEscapePressed: picker.cancelRename()
            }
            AppButton {
                objectName: "saveTagRename"
                text: "Переименовать"
                variant: "primary"
                enabled: renameInput.text.trim().length > 0
                onClicked: picker.saveRename()
            }
            IconButton {
                iconName: "close"
                tip: "Отменить переименование"
                onClicked: picker.cancelRename()
            }
        }
    }
    Flow {
        Layout.fillWidth: true
        Layout.leftMargin: 50 + Theme.spacingSm
        spacing: Theme.spacingXs
        visible: picker.selectedIds.length > 0
        Repeater {
            model: picker.selectedIds
            delegate: TagChip {
                required property var modelData
                readonly property var tagData: picker.tagForId(modelData)
                // A tag deleted while a draft was closed must remain removable.
                name: tagData ? tagData.name : "Удалённый тег"
                objectName: "selectedTag_" + modelData
                editable: !!tagData && !!picker.registry
                selected: picker.editingId === modelData
                removable: true
                onClicked: if (editable) picker.startRename(tagData)
                onRemoveRequested: picker.remove(modelData)
            }
        }
    }

    Label {
        visible: picker.validationError.length > 0
        text: picker.validationError
        textFormat: Text.PlainText
        color: Theme.danger
        font.pixelSize: Theme.fontCaption
        font.family: Theme.fontFamily
        wrapMode: Text.WordWrap
        Layout.fillWidth: true
        Accessible.role: Accessible.AlertMessage
    }
}
