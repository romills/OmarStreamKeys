import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import qs.Commons
import qs.Commons as Commons
import qs.Ui

// The config page. Shows the Home page as it will look on the deck and the settings beside it.
//
//   omarchy-shell shell toggle io.github.romills.omarstreamkeys '{}'
//
// It holds no settings of its own: every change goes through bin/omarstreamkeys, which answers
// with the new state. Nothing on the deck changes until "Set up deck" or "Update deck" is confirmed.
Item {
  id: root

  property var shell: null
  property var manifest: null
  property bool opened: false

  readonly property string program: Qt.resolvedUrl("bin/omarstreamkeys").toString().replace(/^file:\/\//, "")
  property var deck: null
  property int picked: -1
  property string error: ""
  property string asking: ""   // "set-up" or "remove" while the question is up
  property string working: ""
  property var queue: []

  readonly property string problem: {
    if (!root.deck) return ""
    if (!root.deck.opendeck) return strings.t("missing.opendeck")
    if (!root.deck.pillow) return strings.t("missing.pillow")
    return root.deck.device ? "" : strings.t("missing.device")
  }

  function open(payloadJson) {
    root.error = ""
    root.asking = ""
    root.picked = -1
    root.opened = true
    root.run(["state"])
    Qt.callLater(function() { if (root.opened) keys.forceActiveFocus() })
  }
  function close() { root.opened = false }
  function dismiss() {
    if (root.shell && typeof root.shell.hide === "function" && root.manifest) root.shell.hide(root.manifest.id)
    else root.close()
  }

  // Close once the running command is done, so the editor that opens is not behind this page.
  property bool leaving: false
  function leave() { root.leaving = true }

  // One command at a time, in order, so quick changes cannot overwrite each other.
  function run(args) {
    root.queue = root.queue.concat([args])
    root.next()
  }
  function next() {
    if (backend.running || root.queue.length === 0) return
    var args = root.queue[0]
    root.queue = root.queue.slice(1)
    root.working = args[0]
    backend.command = [root.program].concat(args)
    backend.running = true
  }

  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  Process {
    id: backend
    property string answer: ""
    property string complaint: ""
    onStarted: { answer = ""; complaint = "" }
    stdout: StdioCollector { waitForEnd: true; onStreamFinished: backend.answer = text }
    stderr: StdioCollector { waitForEnd: true; onStreamFinished: backend.complaint = text }
    onExited: function(code) {
      // The collectors may finish just after the exit is reported.
      Qt.callLater(function() {
        root.working = ""
        if (code === 0) {
          root.error = ""
          try { root.deck = JSON.parse(backend.answer) } catch (e) { root.error = strings.t("failed") }
        } else {
          var lines = backend.complaint.trim().split("\n")
          root.error = lines[lines.length - 1].slice(0, 200) || strings.t("failed")
        }
        root.next()
        if (root.leaving && root.queue.length === 0) {
          root.leaving = false
          if (root.error === "") root.dismiss()
        }
      })
    }
  }

  OverlayWindow {
    shown: root.opened
    WlrLayershell.namespace: "omarstreamkeys"

    Rectangle {
      anchors.fill: parent
      color: Util.alpha(Commons.Color.background, 0.6)
      MouseArea { anchors.fill: parent; onClicked: root.dismiss() }
    }

    Item {
      id: keys
      anchors.fill: parent
      focus: true
      Keys.onPressed: function(event) {
        if (question.handleKey(event)) event.accepted = true
        else if (event.key === Qt.Key_Escape) { root.dismiss(); event.accepted = true }
      }

      Rectangle {
        id: card
        anchors.centerIn: parent
        width: body.implicitWidth + Style.space(48)
        height: body.implicitHeight + Style.space(44)
        scale: Math.min(1, (keys.width - Style.space(32)) / width, (keys.height - Style.space(32)) / height)
        radius: Style.cornerRadius
        color: Commons.Color.popups.background
        border.color: Commons.Color.popups.border
        border.width: Math.max(1, Style.normalBorderWidth)

        MouseArea { anchors.fill: parent }

        ColumnLayout {
          id: body
          anchors.centerIn: parent
          spacing: Style.space(16)

          RowLayout {
            Layout.fillWidth: true
            Label { text: strings.t("title"); font.pixelSize: Style.font.title; font.bold: true }
            Item { Layout.fillWidth: true }
            Button {
              iconText: "󰅖"
              foreground: Commons.Color.popups.text
              onClicked: root.dismiss()
            }
          }

          Label {
            visible: !root.deck
            text: root.error || strings.t("loading")
          }

          Label {
            visible: root.problem !== ""
            Layout.maximumWidth: Style.space(560)
            wrapMode: Text.WordWrap
            color: Commons.Color.urgent
            text: root.problem
          }

          RowLayout {
            visible: !!root.deck && root.deck.home.length === 15
            spacing: Style.space(32)

            // -- the deck
            ColumnLayout {
              Layout.alignment: Qt.AlignTop
              spacing: Style.space(10)

              PanelSectionHeader { text: strings.t("home.header"); foreground: Commons.Color.popups.text }

              Rectangle {
                implicitWidth: grid.implicitWidth + Style.space(24)
                implicitHeight: grid.implicitHeight + Style.space(24)
                radius: Style.space(12)
                color: "#101216"

                // The deck is a physical object: its first key is on the left in every language.
                Grid {
                  id: grid
                  LayoutMirroring.enabled: false
                  LayoutMirroring.childrenInherit: true
                  anchors.centerIn: parent
                  columns: 5
                  spacing: Style.space(8)

                  Repeater {
                    model: root.deck ? root.deck.home : []
                    delegate: Rectangle {
                      id: key
                      required property int index
                      required property var modelData
                      width: Style.space(76)
                      height: width
                      radius: Style.space(12)
                      color: "black"
                      border.width: root.picked === index || touch.containsMouse ? 2 : 1
                      border.color: root.picked === index ? Commons.Color.accent : (touch.containsMouse ? "#8a93a3" : "#2a2e36")

                      Image {
                        anchors.fill: parent
                        anchors.margins: 3
                        visible: key.modelData.image !== ""
                        source: key.modelData.image ? "file://" + key.modelData.image : ""
                        sourceSize: Qt.size(144, 144)
                        smooth: true
                        mipmap: true
                      }
                      MouseArea {
                        id: touch
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: root.picked = root.picked === key.index ? -1 : key.index
                      }
                    }
                  }
                }
              }

              Label {
                visible: root.picked < 0 || (root.deck && root.picked === root.deck.settingsSlot)
                opacity: 0.7
                text: root.picked < 0 ? strings.t("home.pick") : strings.t("home.fixed")
              }
              SearchableDropdown {
                visible: !!root.deck && root.picked >= 0 && root.picked !== root.deck.settingsSlot
                Layout.fillWidth: true
                label: strings.t("home.key").arg(Commons.I18n.formatNumber(root.picked + 1))
                options: root.deck ? root.deck.choices : []
                value: root.deck && root.picked >= 0 ? root.deck.home[root.picked].key : ""
                onChanged: function(value) { root.run(["set-key", String(root.picked), value]) }
              }
            }

            // -- the settings
            ColumnLayout {
              Layout.alignment: Qt.AlignTop
              Layout.preferredWidth: Style.space(330)
              spacing: Style.space(14)

              PanelSectionHeader { text: strings.t("deck.header"); foreground: Commons.Color.popups.text }

              Label {
                opacity: 0.7
                text: root.deck && root.deck.running ? strings.t("deck.connected") : strings.t("deck.closed")
              }

              Dropdown {
                visible: !!root.deck && root.deck.devices.length > 1
                Layout.fillWidth: true
                label: strings.t("deck.device")
                options: root.deck ? root.deck.devices : []
                value: root.deck ? root.deck.device : ""
                onChanged: function(value) { root.run(["set", "device", value]) }
              }

              Toggle {
                Layout.fillWidth: true
                label: strings.t("monitor.label")
                description: strings.t("monitor.description")
                foreground: Commons.Color.popups.text
                checked: !!root.deck && root.deck.monitor
                onClicked: root.run(["set", "monitor", root.deck.monitor ? "false" : "true"])
              }

              ColumnLayout {
                Layout.fillWidth: true
                spacing: Style.space(4)
                Label { text: strings.t("hold.label").arg(Commons.I18n.formatNumber(slider.liveValue, 1)) }
                PanelSlider {
                  id: slider
                  Layout.fillWidth: true
                  minimum: 0.2
                  maximum: 2
                  step: 0.1
                  value: root.deck ? root.deck.hold : 0.5
                  fillColor: Commons.Color.popups.text
                  knobColor: Commons.Color.popups.text
                  onReleased: function(value) { root.run(["set", "hold", value.toFixed(1)]) }
                }
              }

              PanelSectionHeader {
                Layout.topMargin: Style.space(6)
                text: strings.t("apps.header")
                foreground: Commons.Color.popups.text
              }

              Repeater {
                model: root.deck ? root.deck.apps : []
                delegate: ColumnLayout {
                  id: app
                  required property var modelData
                  Layout.fillWidth: true
                  spacing: Style.space(4)

                  RowLayout {
                    Layout.fillWidth: true
                    spacing: Style.space(8)
                    Label {
                      Layout.fillWidth: true
                      elide: Text.ElideRight
                      opacity: app.modelData.on ? 1 : 0.55
                      text: app.modelData.name
                    }
                    Dropdown {
                      visible: app.modelData.sorts.length > 1 && app.modelData.on
                      Layout.preferredWidth: Style.space(112)
                      showLabel: false
                      options: app.modelData.sorts.map(function(way) { return { value: way, label: strings.t("sort." + way) } })
                      value: app.modelData.sort
                      onChanged: function(value) { root.run(["set", "sort." + app.modelData.id, value]) }
                    }
                    Button {
                      text: strings.t(app.modelData.own ? "apps.edit" : "apps.customise")
                      fontSize: Style.font.caption
                      bordered: true
                      foreground: Commons.Color.popups.text
                      onClicked: { root.run(["edit", app.modelData.id]); root.leave() }
                    }
                    ToggleSwitch {
                      opacity: app.modelData.fixed ? 0 : 1
                      enabled: !app.modelData.fixed
                      checked: app.modelData.on
                      foreground: Commons.Color.popups.text
                      onToggled: root.run(["set", "app." + app.modelData.id, app.modelData.on ? "off" : "on"])
                    }
                  }
                  Label {
                    visible: app.modelData.problem !== ""
                    Layout.fillWidth: true
                    wrapMode: Text.WordWrap
                    color: Commons.Color.urgent
                    font.pixelSize: Style.font.caption
                    text: app.modelData.problem
                  }
                }
              }
            }
          }

          Label {
            visible: !!root.deck && root.error !== ""
            Layout.maximumWidth: Style.space(700)
            wrapMode: Text.WordWrap
            color: Commons.Color.urgent
            text: root.error
          }

          RowLayout {
            visible: !!root.deck && root.problem === ""
            Layout.fillWidth: true
            Button {
              visible: !!root.deck && root.deck.setUp
              enabled: root.working === ""
              text: strings.t("setup.remove")
              foreground: Commons.Color.popups.text
              onClicked: root.asking = "remove"
            }
            Item { Layout.fillWidth: true }
            Label {
              visible: !apply.visible
              opacity: 0.7
              text: root.working === "set-up" || root.working === "remove" ? strings.t("setup.working") : strings.t("setup.current")
            }
            Button {
              id: apply
              visible: !!root.deck && (!root.deck.setUp || root.deck.changed) && root.working !== "set-up" && root.working !== "remove"
              bordered: true
              selected: true
              text: root.deck && root.deck.setUp ? strings.t("setup.update") : strings.t("setup.new")
              foreground: Commons.Color.popups.text
              onClicked: root.asking = "set-up"
            }
          }
        }
      }

      ConfirmDialog {
        id: question
        anchors.fill: parent
        opened: root.asking !== ""
        message: root.asking === "remove" ? strings.t("setup.askRemove")
          : strings.t(root.deck && root.deck.setUp ? "setup.askUpdate" : "setup.askNew")
        onCanceled: root.asking = ""
        onConfirmed: { var what = root.asking; root.asking = ""; root.run([what]) }
      }
    }
  }

  component Label: Text {
    textFormat: Text.PlainText
    color: Commons.Color.popups.text
    font.family: Style.font.family
    font.pixelSize: Style.font.body
  }
}
