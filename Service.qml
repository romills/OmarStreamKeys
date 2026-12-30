import QtQuick
import Quickshell
import Quickshell.Io

// Runs the monitor that keeps live tiles current, for as long as the plugin is enabled and the
// config page's switch is on. The monitor sleeps unless one of this plugin's pages is on the deck.
Item {
  id: root

  property var shell: null
  property var manifest: null

  readonly property string program: Qt.resolvedUrl("bin/omarstreamkeys").toString().replace(/^file:\/\//, "")
  readonly property string configHome: Quickshell.env("XDG_CONFIG_HOME") || (Quickshell.env("HOME") + "/.config")
  property bool wanted: true
  property int failures: 0

  function readSettings() {
    var on = true
    try { on = JSON.parse(settingsFile.text()).monitor !== false } catch (e) {}
    root.wanted = on
    if (on && !monitor.running && !retry.running) monitor.running = true
    else if (!on) { retry.stop(); monitor.running = false }
  }

  Component.onCompleted: readSettings()

  FileView {
    id: settingsFile
    path: root.configHome + "/omarstreamkeys/config.json"
    watchChanges: true
    printErrors: false
    onFileChanged: reload()
    onLoaded: root.readSettings()
  }

  Process {
    id: monitor
    command: [root.program, "watch"]
    stderr: SplitParser { onRead: function(line) { console.warn("omarstreamkeys: " + line) } }
    onStarted: healthy.restart()
    onExited: {
      healthy.stop()
      if (!root.wanted) return
      root.failures = Math.min(root.failures + 1, 6)
      retry.interval = 1000 * Math.pow(2, root.failures)
      retry.restart()
    }
  }

  Timer { id: retry; onTriggered: if (root.wanted) monitor.running = true }
  Timer { id: healthy; interval: 30000; onTriggered: root.failures = 0 }
}
