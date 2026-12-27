import QtQuick

// Wall-clock deadline keeps the display accurate if Qt is busy or suspended.
// A session belongs to the window, so switching pages never restarts it.
QtObject {
    id: session
    property int minutes: 25
    property int seconds: 25 * 60
    property string taskTitle: ""
    property bool started: false
    property bool running: false
    property double deadline: 0
    readonly property string display: String(Math.floor(seconds / 60)).padStart(2, "0")
                                      + ":" + String(seconds % 60).padStart(2, "0")
    signal finished()

    function reset() {
        running = false
        started = false
        seconds = minutes * 60
        taskTitle = ""
    }
    function setMinutes(value) {
        if (!started && value > 0 && value <= 60) {
            minutes = value
            reset()
        }
    }
    function start(title) {
        if (running) return
        if (!started) taskTitle = title || ""
        started = true
        deadline = Date.now() + seconds * 1000
        running = true
    }
    function update() {
        if (!running) return
        seconds = Math.max(0, Math.min(seconds, Math.ceil((deadline - Date.now()) / 1000)))
        if (seconds === 0) {
            reset()
            finished()
        }
    }
    function pause() {
        update()
        running = false
    }
    readonly property Timer ticker: Timer {
        running: session.running
        repeat: true
        interval: 250
        onTriggered: session.update()
    }
}
