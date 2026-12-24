#include "bubbledelegate.h"
#include "emoji.h"
#include <QTextDocument>
#include <QtMath>
#include "models.h"
#include "prefs.h"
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

QPainterPath bubblePath(const QRectF &r, bool) {
    QPainterPath p;
    const int rad = Prefs::i().radius();
    p.addRoundedRect(r, rad, rad);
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
    QRect tr;
    if (!txt.isEmpty() && !m.ems.isEmpty()) {
        // есть кастомные эмодзи — считаем высоту по тексту с картинками
        auto doc = EmojiCache::document(txt, m.ems, opt.font, textMax, Theme::text());
        doc->setTextWidth(textMax);
        tr = QRect(0, 0, qCeil(doc->idealWidth()), qCeil(doc->size().height()));
    } else if (!txt.isEmpty()) {
        tr = fm.boundingRect(QRect(0, 0, textMax, 100000), Qt::TextWordWrap | Qt::AlignLeft, txt);
    }
    L.text = tr;
    L.textH = tr.height();
    const QString tm = QDateTime::fromSecsSinceEpoch(m.date).toString("HH:mm") + (m.out ? "  ✓" : "");
    const int timeW = fm.horizontalAdvance(tm) + 4;
    const int reactW = m.reactions.isEmpty() ? 0 : fm.horizontalAdvance(m.reactions) + 14;
    int w = qMax(qMax(tr.width(), L.imgW), qMax(timeW + reactW, L.senderH ? QFontMetrics(nf).horizontalAdvance(m.senderName) : 0));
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
    const QPainterPath path = bubblePath(QRectF(bub.adjusted(0, 0, -1, -1)), m.out);
    // вид пузырей по выбору: стекло, сплошные или плоские; свои — цвета акцента
    const QColor ac = Theme::accent();
    const int style = Prefs::i().light() ? 1 : Prefs::i().bubbles();
    QColor fill, edge;
    if (style == 0) {            // стекло
        fill = m.out ? QColor(ac.red(), ac.green(), ac.blue(), 46) : QColor(255, 255, 255, 20);
        edge = m.out ? QColor(ac.red(), ac.green(), ac.blue(), 140) : QColor(255, 255, 255, 36);
    } else if (style == 1) {     // сплошные
        fill = m.out ? ac.darker(300) : Theme::panel2();
        edge = m.out ? ac.darker(160) : Theme::line();
    } else {                     // плоские: без рамки, едва заметная подложка
        fill = m.out ? QColor(ac.red(), ac.green(), ac.blue(), 38) : QColor(255, 255, 255, 12);
        edge = Qt::transparent;
    }
    if (m.failed) { fill = QColor(255, 49, 49, 55); edge = QColor(255, 49, 49, 190); }
    p->setPen(edge.alpha() ? QPen(edge, 1) : QPen(Qt::NoPen));
    p->setBrush(fill);
    p->drawPath(path);
    const QColor ink = Theme::text();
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
            p->drawText(ir, Qt::AlignCenter, m.photoPath.isEmpty() ? (m.photoManual ? "⬇  Нажмите, чтобы загрузить фото" : "Загружаю фото…") : "Фото");
        } else {
            p->drawPixmap(ir, pm.scaled(ir.size() * p->device()->devicePixelRatio(), Qt::KeepAspectRatioByExpanding, Qt::SmoothTransformation));
        }
        p->restore();
        y += L.imgH + kGap;
    }
    p->setPen(ink);
    const bool photoOnlyText = m.photoId && (m.text == QStringLiteral("🖼 Фото"));
    if (!photoOnlyText && L.textH) {
        if (!m.ems.isEmpty()) {
            auto doc = EmojiCache::document(m.text, m.ems, opt.font, L.w - 2 * kPad + 2, ink);
            p->save();
            p->translate(bub.left() + kPad, y);
            doc->drawContents(p);
            p->restore();
        } else {
            p->drawText(QRect(bub.left() + kPad, y, L.w - 2 * kPad + 2, L.textH), Qt::TextWordWrap | Qt::AlignLeft | Qt::AlignTop, m.text);
        }
        y += L.textH + kGap;
    }
    QString tm = QDateTime::fromSecsSinceEpoch(m.date).toString("HH:mm");
    if (m.edited) tm = "изм. " + tm;
    QString mark;
    QColor mc = m.out && !m.failed ? Theme::accent() : Theme::muted();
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
    if (!m.reactions.isEmpty()) {
        p->setFont(opt.font);
        p->setPen(Theme::accent());
        p->drawText(QRect(bub.left() + kPad, bub.bottom() - kPad - 14, L.w - 2 * kPad, 18), Qt::AlignLeft | Qt::AlignVCenter, m.reactions);
    }
    p->restore();
}

// ---------------------------------------------------------------------------

QSize ChatDelegate::sizeHint(const QStyleOptionViewItem &, const QModelIndex &) const {
    return QSize(300, Prefs::i().density() == 1 ? 54 : 68);
}

void ChatDelegate::paint(QPainter *p, const QStyleOptionViewItem &opt, const QModelIndex &idx) const {
    const ChatInfo c = idx.data(ChatModel::InfoRole).value<ChatInfo>();
    p->save();
    p->setRenderHint(QPainter::Antialiasing);
    const QRect r = opt.rect;
    const QRect card = r.adjusted(8, 3, -8, -3);
    if (opt.state & QStyle::State_Selected) {
        p->setPen(QPen(Theme::purple(), 1));
        p->setBrush(QColor(139, 92, 246, 64));
        p->drawRoundedRect(card, 12, 12);
    } else if (opt.state & QStyle::State_MouseOver) {
        p->setPen(Qt::NoPen);
        p->setBrush(QColor(255, 255, 255, 14));
        p->drawRoundedRect(card, 12, 12);
    }
    const int av = r.height() < 60 ? 36 : 46;
    const int rowTop = r.height() < 60 ? 6 : 12, rowTop2 = r.height() < 60 ? 28 : 36;
    QPixmap photo;
    if (!c.photoPath.isEmpty()) photo = loadPhoto(c.photoPath);
    p->drawPixmap(r.left() + 16, r.top() + (r.height() - av) / 2, Theme::avatar(c.title, c.id, av, photo, c.online));
    const int tx = r.left() + 16 + av + 12;
    const int rw = r.right() - 12 - tx;
    QFont tf = opt.font;
    tf.setWeight(QFont::DemiBold);
    const QString tm = Theme::timeText(c.lastDate);
    p->setFont(opt.font);
    const int tmw = QFontMetrics(opt.font).horizontalAdvance(tm);
    p->setPen(c.unread > 0 && !c.muted ? Theme::accent() : Theme::muted());
    p->drawText(QRect(r.right() - 12 - tmw, r.top() + rowTop, tmw, 20), Qt::AlignRight | Qt::AlignVCenter, tm);
    p->setFont(tf);
    p->setPen(Theme::text());
    const QString title = QFontMetrics(tf).elidedText((c.kind == "channel" ? "📢 " : c.kind == "group" ? "👥 " : "") + c.title, Qt::ElideRight, rw - tmw - 8);
    p->drawText(QRect(tx, r.top() + rowTop, rw - tmw - 8, 20), Qt::AlignLeft | Qt::AlignVCenter, title);
    p->setFont(opt.font);
    p->setPen(Theme::muted());
    int bw = 0;
    if (c.unread > 0) {
        const QString n = c.unread > 999 ? "999+" : QString::number(c.unread);
        bw = qMax(22, QFontMetrics(opt.font).horizontalAdvance(n) + 14);
        const QRect b(r.right() - 12 - bw, r.top() + rowTop2, bw, 20);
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
    p->drawText(QRect(tx, r.top() + rowTop2, rw - bw, 20), Qt::AlignLeft | Qt::AlignVCenter,
                QFontMetrics(opt.font).elidedText(last, Qt::ElideRight, rw - bw));
    p->restore();
}
