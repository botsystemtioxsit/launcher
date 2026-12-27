import QtQuick

// Список чатов телефона. Рисуется и прокручивается на видеокарте (Qt Quick): процессор кадры не рисует и в видеопамять их не заливает,
// поэтому нет ни лагов, ни «шва» из двух разных кадров, как у списка из обычных виджетов.
Rectangle {
    id: root
    color: gs.field
    radius: gs.round
    clip: true
    signal tapped(int row)
    signal held(int x, int y)
    function rowAt(x, y) { return list.indexAt(x, y + list.contentY) }

    ListView {
        id: list
        anchors.fill: parent
        model: rows
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        flickDeceleration: 2600
        maximumFlickVelocity: 9000
        cacheBuffer: 900
        delegate: Item {
            id: row
            width: list.width
            height: gs.rowH
            readonly property int av: gs.rowH < 60 ? 36 : 46
            readonly property int top1: gs.rowH < 60 ? 6 : 12
            readonly property int top2: gs.rowH < 60 ? 28 : 36

            Rectangle {
                anchors.fill: parent
                anchors.leftMargin: 8; anchors.rightMargin: 8; anchors.topMargin: 3; anchors.bottomMargin: 3
                radius: gs.rad12
                color: gs.press
                visible: ma.pressed
            }
            Image {
                x: 16
                y: (row.height - row.av) / 2
                width: row.av; height: row.av
                source: "image://gsav/" + chatId + "/" + photoKey
                asynchronous: false
                cache: true
                smooth: true
                fillMode: Image.PreserveAspectFit
            }
            Text {
                id: tm
                anchors.right: parent.right
                anchors.rightMargin: 12
                y: row.top1
                height: 20
                verticalAlignment: Text.AlignVCenter
                text: time
                color: (unread > 0 && !muted) ? gs.accent : gs.muted
                font.family: gs.family
                font.pixelSize: gs.small
            }
            Text {
                id: ti
                x: 16 + row.av + 12
                y: row.top1
                height: 20
                width: row.width - x - 12 - tm.width - 8
                verticalAlignment: Text.AlignVCenter
                text: title
                elide: Text.ElideRight
                color: gs.text
                font.family: gs.family
                font.pixelSize: gs.base
                font.weight: Font.DemiBold
            }
            Rectangle {
                id: badge
                visible: unread > 0
                anchors.right: parent.right
                anchors.rightMargin: 12
                y: row.top2
                height: 20
                width: Math.max(22, bt.implicitWidth + 14)
                radius: gs.rad6
                color: muted ? gs.line : gs.accent
                Text {
                    id: bt
                    anchors.centerIn: parent
                    text: unread > 999 ? "999+" : unread
                    color: muted ? gs.text : gs.bg
                    font.family: gs.family
                    font.pixelSize: gs.small
                    font.weight: Font.DemiBold
                }
            }
            Text {
                x: ti.x
                y: row.top2
                height: 20
                width: row.width - x - 12 - (badge.visible ? badge.width + 8 : 0)
                verticalAlignment: Text.AlignVCenter
                text: last
                elide: Text.ElideRight
                color: gs.muted
                font.family: gs.family
                font.pixelSize: gs.base
            }
            MouseArea {
                id: ma
                anchors.fill: parent
                onClicked: root.tapped(index)
                onPressAndHold: (mouse) => { var p = ma.mapToItem(root, mouse.x, mouse.y); root.held(p.x, p.y) }
            }
        }
    }
    Rectangle {      // тонкая полоска прокрутки справа
        visible: list.contentHeight > list.height && (list.moving || list.dragging)
        anchors.right: parent.right
        anchors.rightMargin: 3
        width: 3; radius: 2
        color: gs.muted
        opacity: 0.55
        height: Math.max(36, list.height * list.height / list.contentHeight)
        y: list.height * list.visibleArea.yPosition + 0
    }
}
