#include "bubbledelegate.h"
#include "models.h"
#include "theme.h"
#include <QDateTime>
#include <QFontMetrics>
#include <QPainter>
#include <QPainterPath>
#include <QPixmapCache>

namespace {
const int kPad = 10, kGap = 3, kMaxPhoto = 300;

QPixmap loadPhoto(const QString &path) {
    QPixmap pm;
    if (!QPixmapCache::find(path, &pm)) {
        pm.load(path);
        if (!pm.isNull()) QPixmapCache::insert(path, pm);
    }
    return pm;
}

// Пузырь с «срезанным» нижним углом (у своих — справа, у чужих — слева): косой срез из логотипа вместо привычного «хвостика».
QPainterPath bubblePath(const QRectF &r, bool out) {
    const qreal R = 11, C = 13;
    const qreal l = r.left(), t = r.top(), rt = r.right(), b = r.bottom();
    QPainterPath p;
    p.moveTo(l + R, t);
    p.lineTo(rt - R, t);
    p.arcTo(rt - 2 * R, t, 2 * R, 2 * R, 90, -90);
    if (out) { p.lineTo(rt, b - C); p.lineTo(rt - C, b); p.lineTo(l + R, b); p.arcTo(l, b - 2 * R, 2 * R, 2 * R, 270, -90); }
    else { p.lineTo(rt, b - R); p.arcTo(rt - 2 * R, b - 2 * R, 2 * R, 2 * R, 0, -90); p.lineTo(l + C, b); p.lineTo(l, b - C); }
    p.lineTo(l, t + R);
    p.arcTo(l, t, 2 * R, 2 * R, 180, -90);
    p.closeSubpath();
    return p;
}

bool sameDay(qint64 a, qint64 b) {
    return QDateTime::fromSecsSinceEpoch(a).date() == QDateTime::fromSecsSinceEpoch(b).date();
}
}

BubbleDelegate::BubbleDelegate(bool g, QObject *parent) : QStyledItemDelegate(parent), group_(g) {}

BubbleDelegate::Layout BubbleDelegate::layoutFor(const QStyleOptionViewItem &opt, const QModelIndex &idx) const {
    const MsgInfo m = idx.data(MessageModel::InfoRole).value<MsgInfo>();
    Layout L{};
    const int row = idx.row();
    bool newDay = row == 0;
    if (row > 0) {
        const MsgInfo prev = idx.model()->index(row - 1, 0).data(MessageModel::InfoRole).value<MsgInfo>();
        newDay = !sameDay(prev.date, m.date);
    }
    L.dayH = newDay ? 34 : 0;
    const int maxW = qBound(220, int(opt.rect.width() * 0.72), 560);
    const QFontMetrics fm(opt.font);
    QFont nf = opt.font;
    nf.setWeight(QFont::DemiBold);
    L.senderH = (group_ && !m.out && !m.senderName.isEmpty()) ? QFontMetrics(nf).height() + 2 : 0;
    if (m.photoId) {
        const int pw = qMax(60, m.photoW), ph = qMax(60, m.photoH);
        const double k = qMin(1.0, double(kMaxPhoto) / qMax(pw, ph));
        L.imgW = int(pw * k);
        L.imgH = int(ph * k);
    }
    const bool photoOnlyText = m.photoId && (m.text == QStringLiteral("🖼 Фото"));
    const QString txt = photoOnlyText ? QString() : m.text;
    const int textMax = qMax(L.imgW, maxW - 2 * kPad);
    QRect tr = txt.isEmpty() ? QRect() : fm.boundingRect(QRect(0, 0, textMax, 100000), Qt::TextWordWrap | Qt::AlignLeft, txt);
    L.text = tr;
    L.textH = tr.height();
    const QString tm = QDateTime::fromSecsSinceEpoch(m.date).toString("HH:mm") + (m.out ? "  ✓" : "");
    const int timeW = fm.horizontalAdvance(tm) + 4;
    int w = qMax(qMax(tr.width(), L.imgW), qMax(timeW, L.senderH ? QFontMetrics(nf).horizontalAdvance(m.senderName) : 0));
    L.w = w + 2 * kPad;
    L.h = L.senderH + (L.imgH ? L.imgH + kGap : 0) + (L.textH ? L.textH + kGap : 0) + fm.height() - 2 + 2 * kPad - 4;
    return L;
}

QSize BubbleDelegate::sizeHint(const QStyleOptionViewItem &opt, const QModelIndex &idx) const {
    const Layout L = layoutFor(opt, idx);
    return QSize(opt.rect.width(), L.dayH + L.h + 6);
}

void BubbleDelegate::paint(QPainter *p, const QStyleOptionViewItem &opt, const QModelIndex &idx) const {
    const MsgInfo m = idx.data(MessageModel::InfoRole).value<MsgInfo>();
    const Layout L = layoutFor(opt, idx);
    p->save();
    p->setRenderHint(QPainter::Antialiasing);
    p->setFont(opt.font);
    const QFontMetrics fm(opt.font);
    QRect r = opt.rect;
    if (L.dayH) {
        const QString d = Theme::dayText(m.date).toUpper();
        QFont df = opt.font;
        df.setWeight(QFont::Bold);
        df.setLetterSpacing(QFont::AbsoluteSpacing, 1.5);
        df.setPixelSize(qMax(10, int((opt.font.pixelSize() > 0 ? opt.font.pixelSize() : 14) * 0.8)));
        p->setFont(df);
        const int dw = QFontMetrics(df).horizontalAdvance(d) + 20;
        const int cy = r.top() + 17;
        p->setPen(QPen(Theme::line(), 1));
        p->drawLine(r.left() + 16, cy, r.center().x() - dw / 2, cy);
        p->drawLine(r.center().x() + dw / 2, cy, r.right() - 16, cy);
        p->setPen(Theme::accent());
        p->drawText(QRect(r.center().x() - dw / 2, r.top() + 6, dw, 22), Qt::AlignCenter, d);
        p->setFont(opt.font);
    }
    const int top = r.top() + L.dayH + 3;
    const int x = m.out ? r.right() - 14 - L.w : r.left() + 14;
    const QRect bub(x, top, L.w, L.h);
    const QPainterPath path = bubblePath(QRectF(bub), m.out);
    p->setPen(Qt::NoPen);
    p->setBrush(m.failed ? QColor("#4A1A25") : (m.out ? Theme::accent() : Theme::panel2()));
    p->drawPath(path);
    if (!m.out && !m.failed) {                      // чужие: тонкая фиолетовая черта слева
        p->save();
        p->setClipPath(path);
        p->fillRect(QRect(bub.left(), bub.top(), 3, bub.height()), Theme::purple());
        p->restore();
    }
    const QColor ink = m.out && !m.failed ? Theme::bg() : Theme::text();
    int y = bub.top() + kPad - 2;
    if (L.senderH) {
        QFont nf = opt.font;
        nf.setWeight(QFont::DemiBold);
        p->setFont(nf);
        p->setPen(Theme::colorFor(m.senderUser));
        p->drawText(QRect(bub.left() + kPad + 2, y, L.w - 2 * kPad, L.senderH), Qt::AlignLeft | Qt::AlignVCenter, m.senderName);
        p->setFont(opt.font);
        y += L.senderH;
    }
    if (L.imgH) {
        const QRect ir(bub.left() + kPad, y, L.imgW, L.imgH);
        QPainterPath ip;
        ip.addRoundedRect(ir, 8, 8);
        p->save();
        p->setClipPath(ip);
        const QPixmap pm = m.photoPath.isEmpty() ? QPixmap() : loadPhoto(m.photoPath);
        if (pm.isNull()) {
            p->fillRect(ir, Theme::bg());
            p->setPen(Theme::muted());
            p->drawText(ir, Qt::AlignCenter, m.photoPath.isEmpty() ? "Загружаю фото…" : "Фото");
        } else {
            p->drawPixmap(ir, pm.scaled(ir.size() * p->device()->devicePixelRatio(), Qt::KeepAspectRatioByExpanding, Qt::SmoothTransformation));
        }
        p->restore();
        y += L.imgH + kGap;
    }
    p->setPen(ink);
    const bool photoOnlyText = m.photoId && (m.text == QStringLiteral("🖼 Фото"));
    if (!photoOnlyText && L.textH) {
        p->drawText(QRect(bub.left() + kPad, y, L.w - 2 * kPad + 2, L.textH), Qt::TextWordWrap | Qt::AlignLeft | Qt::AlignTop, m.text);
        y += L.textH + kGap;
    }
    QString tm = QDateTime::fromSecsSinceEpoch(m.date).toString("HH:mm");
    if (m.edited) tm = "изм. " + tm;
    QString mark;
    QColor mc = m.out && !m.failed ? QColor("#6B5A2A") : Theme::muted();
    if (m.out) {
        if (m.failed) { mark = "  !"; mc = Theme::red(); }
        else if (m.pending) mark = "  …";
        else mark = "  ✓✓";
    }
    QFont sf = opt.font;
    sf.setPixelSize(qMax(10, int(opt.font.pixelSize() > 0 ? opt.font.pixelSize() * 0.8 : opt.font.pointSizeF() * 1.05)));
    p->setFont(sf);
    p->setPen(mc);
    p->drawText(QRect(bub.left() + kPad, bub.bottom() - kPad - 12, L.w - 2 * kPad, 16), Qt::AlignRight | Qt::AlignVCenter, tm + mark);
    p->restore();
}

// ---------------------------------------------------------------------------

void ChatDelegate::paint(QPainter *p, const QStyleOptionViewItem &opt, const QModelIndex &idx) const {
    const ChatInfo c = idx.data(ChatModel::InfoRole).value<ChatInfo>();
    p->save();
    p->setRenderHint(QPainter::Antialiasing);
    const QRect r = opt.rect;
    if (opt.state & QStyle::State_Selected) {
        p->fillRect(r, Theme::panel2());
        QPolygonF slash;                                   // косая жёлтая черта, как «/» в логотипе
        slash << QPointF(r.left() + 7, r.top() + 14) << QPointF(r.left() + 11, r.top() + 14) << QPointF(r.left() + 5, r.bottom() - 13) << QPointF(r.left() + 1, r.bottom() - 13);
        p->setPen(Qt::NoPen);
        p->setBrush(Theme::accent());
        p->drawPolygon(slash);
    } else if (opt.state & QStyle::State_MouseOver) p->fillRect(r, Theme::panel());
    const int av = 46;
    QPixmap photo;
    if (!c.photoPath.isEmpty()) photo = loadPhoto(c.photoPath);
    p->drawPixmap(r.left() + 16, r.top() + (r.height() - av) / 2, Theme::avatar(c.title, c.id, av, photo));
    const int tx = r.left() + 16 + av + 12;
    const int rw = r.right() - 12 - tx;
    QFont tf = opt.font;
    tf.setWeight(QFont::DemiBold);
    const QString tm = Theme::timeText(c.lastDate);
    p->setFont(opt.font);
    const int tmw = QFontMetrics(opt.font).horizontalAdvance(tm);
    p->setPen(c.unread > 0 && !c.muted ? Theme::accent() : Theme::muted());
    p->drawText(QRect(r.right() - 12 - tmw, r.top() + 12, tmw, 20), Qt::AlignRight | Qt::AlignVCenter, tm);
    p->setFont(tf);
    p->setPen(Theme::text());
    const QString title = QFontMetrics(tf).elidedText((c.kind == "channel" ? "📢 " : c.kind == "group" ? "👥 " : "") + c.title, Qt::ElideRight, rw - tmw - 8);
    p->drawText(QRect(tx, r.top() + 12, rw - tmw - 8, 20), Qt::AlignLeft | Qt::AlignVCenter, title);
    p->setFont(opt.font);
    p->setPen(Theme::muted());
    int bw = 0;
    if (c.unread > 0) {
        const QString n = c.unread > 999 ? "999+" : QString::number(c.unread);
        bw = qMax(22, QFontMetrics(opt.font).horizontalAdvance(n) + 14);
        const QRect b(r.right() - 12 - bw, r.top() + 36, bw, 20);
        p->setPen(Qt::NoPen);
        p->setBrush(c.muted ? Theme::line() : Theme::accent());
        p->drawRoundedRect(b, 6, 6);
        p->setPen(c.muted ? Theme::text() : Theme::bg());
        QFont bf = opt.font;
        bf.setWeight(QFont::DemiBold);
        p->setFont(bf);
        p->drawText(b, Qt::AlignCenter, n);
        bw += 8;
        p->setFont(opt.font);
    }
    p->setPen(Theme::muted());
    const QString last = (c.lastOut ? "Вы: " : "") + c.lastText;
    p->drawText(QRect(tx, r.top() + 36, rw - bw, 20), Qt::AlignLeft | Qt::AlignVCenter,
                QFontMetrics(opt.font).elidedText(last, Qt::ElideRight, rw - bw));
    p->restore();
}
