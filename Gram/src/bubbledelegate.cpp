#include "bubbledelegate.h"
#include "emoji.h"
#include <QMouseEvent>
#include <QTextDocument>
#include <QtMath>
#include "models.h"
#include "prefs.h"
#include "theme.h"
#include <QDateTime>
#include <QFontMetrics>
#include <QPainter>
#include <QLinearGradient>
#include <QPainterPath>
#include <QPixmapCache>

namespace {
const int kPad = 10, kGap = 3, kMaxPhoto = 300;
const int kSide = 46, kTopPad = 16, kAv = 28;      // поля под аватарки и красные линии ответов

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
    const int rad = Theme::rad(Prefs::i().radius());
    p.addRoundedRect(r, rad, rad);
    return p;
}

bool sameDay(qint64 a, qint64 b) {
    return QDateTime::fromSecsSinceEpoch(a).date() == QDateTime::fromSecsSinceEpoch(b).date();
}
}

BubbleDelegate::BubbleDelegate(bool g, QObject *parent) : QStyledItemDelegate(parent), group_(g) {
    connect(&Prefs::i(), &Prefs::changed, this, [this] { ++epoch_; layouts_.clear(); });
}

namespace {
// Сообщение без копирования (у модели переписки оно лежит в списке); для чужой модели — копия
struct MsgRef {
    const MsgInfo *p = nullptr;
    MsgInfo own;
    MsgRef(const QModelIndex &idx, int row) {
        if (auto *mm = qobject_cast<const MessageModel *>(idx.model())) p = mm->byRow(row);
        if (!p) { own = idx.model() ? idx.model()->index(row, 0).data(MessageModel::InfoRole).value<MsgInfo>() : MsgInfo(); p = &own; }
    }
    const MsgInfo &operator*() const { return *p; }
};
inline quint64 mix(quint64 h, quint64 x) { return (h ^ x) * 1099511628211ULL + 0x9E3779B97F4A7C15ULL; }
}

BubbleDelegate::Layout BubbleDelegate::layoutFor(const QStyleOptionViewItem &opt, const QModelIndex &idx) const {
    const int row = idx.row();
    const MsgRef mr(idx, row);
    const MsgInfo &m = *mr;
    bool newDay = row == 0;
    if (row > 0) {
        const MsgRef pr(idx, row - 1);
        newDay = !sameDay((*pr).date, m.date);
    }
    // всё, от чего зависит раскладка: тот же ключ — тот же результат
    quint64 key = 1469598103934665603ULL;
    key = mix(key, quint64(m.id)); key = mix(key, quint64(opt.rect.width()));
    key = mix(key, quint64(opt.font.pixelSize() + 1000 * qRound(opt.font.pointSizeF()) + 1000000 * int(opt.font.weight())));
    key = mix(key, qHash(opt.font.family()));
    key = mix(key, quint64(newDay) | quint64(group_) << 1 | quint64(m.out) << 2 | quint64(m.photoId != 0) << 3);
    key = mix(key, qHash(m.text)); key = mix(key, qHash(m.reactions)); key = mix(key, qHash(m.senderName));
    key = mix(key, quint64(m.photoW) << 20 | quint64(m.photoH)); key = mix(key, quint64(m.ems.size()));
    key = mix(key, quint64(m.date));
    if (const auto it = layouts_.constFind(key); it != layouts_.constEnd()) return *it;
    Layout L{};
    L.dayH = newDay ? 34 : 0;
    const int maxW = qBound(220, int((opt.rect.width() - 2 * kSide) * 0.8), 560);
    const QFontMetrics fm(opt.font);
    QFont nf = opt.font;
    nf.setWeight(QFont::DemiBold);
    L.senderH = (group_ && !m.out && !m.senderName.isEmpty()) ? QFontMetrics(nf).height() + 2 : 0;
    if (m.photoId) {
        const int pw = qMax(60, m.photoW), ph = qMax(60, m.photoH);
        const int availW = qMax(120, opt.rect.width() - 2 * kSide - 2 * kPad);      // узкое окно: картинка не шире поля переписки
        const double k = qMin(qMin(1.0, double(kMaxPhoto) / qMax(pw, ph)), double(availW) / pw);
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
    L.w = qMin(w + 2 * kPad, qMax(160, opt.rect.width() - 2 * kSide));
    L.h = L.senderH + (L.imgH ? L.imgH + kGap : 0) + (L.textH ? L.textH + kGap : 0) + fm.height() - 2 + 2 * kPad - 4;
    if (layouts_.size() > 4000) layouts_.clear();
    layouts_.insert(key, L);
    return L;
}

QSize BubbleDelegate::sizeHint(const QStyleOptionViewItem &opt, const QModelIndex &idx) const {
    const Layout L = layoutFor(opt, idx);
    return QSize(opt.rect.width(), L.dayH + kTopPad + L.h + 6);
}

QRect BubbleDelegate::bubbleRect(const QStyleOptionViewItem &opt, const QModelIndex &idx) const {
    const MsgRef mr(idx, idx.row());
    const MsgInfo &m = *mr;
    const Layout L = layoutFor(opt, idx);
    const QRect r = opt.rect;
    return QRect(m.out ? r.right() - kSide - L.w : r.left() + kSide, r.top() + L.dayH + kTopPad, L.w, L.h);
}

QRect BubbleDelegate::avatarRect(const QStyleOptionViewItem &opt, const QModelIndex &idx) const {
    const MsgRef mr(idx, idx.row());
    const MsgInfo &m = *mr;
    const QRect bub = bubbleRect(opt, idx);
    const QPointF c = m.out ? QPointF(bub.right() + 4, bub.top() - 4) : QPointF(bub.left() - 4, bub.top() - 4);
    const qreal ar = kAv / 2.0 + 2.5;
    return QRectF(c.x() - ar, c.y() - ar, 2 * ar, 2 * ar).toAlignedRect();
}

void BubbleDelegate::paint(QPainter *p, const QStyleOptionViewItem &opt, const QModelIndex &idx) const {
    const MsgRef mr(idx, idx.row());
    const MsgInfo &m = *mr;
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
    const int top = r.top() + L.dayH + kTopPad;
    const int x = m.out ? r.right() - kSide - L.w : r.left() + kSide;
    const QRect bub(x, top, L.w, L.h);
    // Тело пузыря (фон, текст, время, реакции, планка ответа) — отдельной функцией: рисуется либо прямо, либо один раз в готовую картинку
    auto drawBody = [&](QPainter *p, const QRect &bub) {
    const QPainterPath path = bubblePath(QRectF(bub.adjusted(0, 0, -1, -1)), m.out);
        // вид пузырей по выбору: стекло, сплошные или плоские; свои — цвета акцента
        const QColor ac = Theme::outTone();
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
        QBrush fillBrush(fill);
        if (m.out && !m.failed && Theme::outTone2().isValid()) {      // градиент своих сообщений, как в темах Telegram
            QColor c1 = ac, c2 = Theme::outTone2();
            if (style == 0) { c1.setAlpha(64); c2.setAlpha(64); }
            else if (style == 1) { c1 = c1.darker(300); c2 = c2.darker(300); }
            else { c1.setAlpha(52); c2.setAlpha(52); }
            QLinearGradient g(bub.topLeft(), bub.bottomLeft());
            g.setColorAt(0, c1);
            g.setColorAt(1, c2);
            fillBrush = QBrush(g);
        }
        p->setPen(edge.alpha() ? QPen(edge, 1) : QPen(Qt::NoPen));
        p->setBrush(fillBrush);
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
            ip.addRoundedRect(ir, Theme::rad(8), Theme::rad(8));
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
        if (m.replyTo) {     // красная планка на краю пузыря: это ответ (линию к исходному сообщению рисует MessageView)
            p->setPen(Qt::NoPen);
            p->setBrush(Theme::replyTone());
            p->drawRoundedRect(QRectF(bub.left() - 2.5, bub.top() + 7, 5, qMax(10, bub.height() - 14)), 2.5, 2.5);
        }
};
    const bool cacheable = !m.photoId && m.ems.isEmpty();       // с фото и своими эмодзи содержимое приходит позже — их рисуем каждый раз
    if (cacheable) {
        constexpr int pad = 8;                                  // место под планку ответа за краем пузыря
        const qreal dpr = p->device()->devicePixelRatioF();
        quint64 sig = mix(1469598103934665603ULL, qHash(m.text)); sig = mix(sig, qHash(m.reactions)); sig = mix(sig, qHash(m.senderName));
        sig = mix(sig, quint64(m.out) | quint64(m.failed) << 1 | quint64(m.pending) << 2 | quint64(m.edited) << 3 | quint64(m.replyTo != 0) << 4 | quint64(group_) << 5);
        sig = mix(sig, quint64(m.date)); sig = mix(sig, quint64(m.senderUser));
        sig = mix(sig, qHash(opt.font.family())); sig = mix(sig, quint64(opt.font.pixelSize() + 1000 * qRound(opt.font.pointSizeF())));
        const QString key = QString("bb:%1:%2:%3x%4:%5:%6").arg(epoch_).arg(m.id).arg(L.w).arg(L.h).arg(dpr).arg(sig);
        QPixmap pm;
        if (!QPixmapCache::find(key, &pm)) {
            pm = QPixmap((QSizeF(L.w + 2 * pad, L.h + 2 * pad) * dpr).toSize());
            pm.setDevicePixelRatio(dpr);
            pm.fill(Qt::transparent);
            QPainter q(&pm);
            q.setRenderHint(QPainter::Antialiasing);
            q.setFont(opt.font);
            drawBody(&q, QRect(pad, pad, L.w, L.h));
            q.end();
            QPixmapCache::insert(key, pm);
        }
        p->drawPixmap(bub.topLeft() - QPoint(pad, pad), pm);
    } else {
        drawBody(p, bub);
    }
    {   // аватарка автора на углу пузыря (у своих — справа)
        const QPointF c = m.out ? QPointF(bub.right() + 4, bub.top() - 4) : QPointF(bub.left() - 4, bub.top() - 4);
        p->setPen(Qt::NoPen);
        p->setBrush(Theme::bg());
        const qreal ar = kAv / 2.0 + 2.5;
        p->drawRoundedRect(QRectF(c.x() - ar, c.y() - ar, 2 * ar, 2 * ar), ar * Theme::roundK(), ar * Theme::roundK());
        const QPixmap av = avatarFor ? avatarFor(m, kAv) : Theme::avatar(m.senderName, m.out ? 1 : m.senderUser, kAv);
        p->drawPixmap(QPointF(c.x() - kAv / 2.0, c.y() - kAv / 2.0), av);
    }
    p->restore();
}

// ---------------------------------------------------------------------------

bool MessageView::avatarAt(const QPoint &pos, MsgInfo *out) const {
    auto *bd = qobject_cast<BubbleDelegate *>(itemDelegate());
    const QModelIndex idx = indexAt(pos);
    if (!bd || !idx.isValid()) return false;
    QStyleOptionViewItem opt;
    initViewItemOption(&opt);
    opt.rect = visualRect(idx);
    if (!bd->avatarRect(opt, idx).contains(pos)) return false;
    if (out) *out = idx.data(MessageModel::InfoRole).value<MsgInfo>();
    return true;
}

void MessageView::mouseReleaseEvent(QMouseEvent *e) {
    MsgInfo m;
    if (e->button() == Qt::LeftButton && avatarAt(e->pos(), &m)) { emit avatarClicked(m); e->accept(); return; }
    QListView::mouseReleaseEvent(e);
}

void MessageView::mouseMoveEvent(QMouseEvent *e) {
    viewport()->setCursor(avatarAt(e->pos(), nullptr) ? Qt::PointingHandCursor : Qt::ArrowCursor);
    QListView::mouseMoveEvent(e);
}

void MessageView::paintEvent(QPaintEvent *e) {
    QListView::paintEvent(e);
    auto *mm = qobject_cast<MessageModel *>(model());
    auto *bd = qobject_cast<BubbleDelegate *>(itemDelegate());
    if (!mm || !bd || mm->count() == 0) return;
    QPainter p(viewport());
    p.setRenderHint(QPainter::Antialiasing);
    QPen pen(Theme::replyTone(), 2.2);
    pen.setCapStyle(Qt::RoundCap);
    pen.setJoinStyle(Qt::RoundJoin);
    p.setPen(pen);
    const QRect vp = viewport()->rect();
    const qreal trunk = 17;
    for (int row = 0; row < mm->count(); ++row) {
        const MsgInfo *m = mm->byRow(row);
        if (!m || !m->replyTo) continue;
        const int pr = mm->rowOf(m->replyTo);
        if (pr < 0 || pr == row) continue;                // исходного сообщения нет в загруженной части — остаётся только планка
        const QModelIndex ci = mm->index(row), pi = mm->index(pr);
        const QRect cr = visualRect(ci), prr = visualRect(pi);
        if (cr.isNull() || prr.isNull()) continue;
        if (qMax(cr.bottom(), prr.bottom()) < 0 || qMin(cr.top(), prr.top()) > vp.bottom()) continue;   // вся ветка вне окна
        QStyleOptionViewItem oc;
        initViewItemOption(&oc);
        QStyleOptionViewItem op = oc;
        oc.rect = cr;
        op.rect = prr;
        const QRect cb = bd->bubbleRect(oc, ci), pb = bd->bubbleRect(op, pi);
        const qreal py = pb.top() + qMin(pb.height() / 2.0, 22.0), cy = cb.top() + qMin(cb.height() / 2.0, 22.0);
        const qreal rad = qMax(2.0, qMin(10.0, (cy - py) / 2.0 - 1));
        QPainterPath path;
        path.moveTo(pb.left() - 2.5, py);
        path.lineTo(trunk + rad, py);
        path.quadTo(trunk, py, trunk, py + rad);
        path.lineTo(trunk, cy - rad);
        path.quadTo(trunk, cy, trunk + rad, cy);
        path.lineTo(cb.left() - 3, cy);
        p.drawPath(path);
    }
}

// ---------------------------------------------------------------------------

void RailDelegate::paint(QPainter *p, const QStyleOptionViewItem &opt, const QModelIndex &idx) const {
    const ChatInfo c = idx.data(ChatModel::InfoRole).value<ChatInfo>();
    p->save();
    p->setRenderHint(QPainter::Antialiasing);
    const QRect r = opt.rect;
    const int av = 54;
    const QPoint tl(r.left() + (r.width() - av) / 2, r.top() + (r.height() - av) / 2);
    const QRect ar(tl, QSize(av, av));
    if (opt.state & QStyle::State_Selected) {
        p->setPen(QPen(Theme::accent(), 3));
        p->setBrush(Qt::NoBrush);
        p->drawRoundedRect(ar.adjusted(-5, -5, 5, 5), (av / 2 + 5) * Theme::roundK(), (av / 2 + 5) * Theme::roundK());
    } else if (opt.state & QStyle::State_MouseOver) {
        p->setPen(QPen(QColor(255, 255, 255, 80), 2));
        p->setBrush(Qt::NoBrush);
        p->drawRoundedRect(ar.adjusted(-4, -4, 4, 4), (av / 2 + 4) * Theme::roundK(), (av / 2 + 4) * Theme::roundK());
    }
    QPixmap photo;
    if (!c.photoPath.isEmpty()) photo = loadPhoto(c.photoPath);
    p->drawPixmap(tl, Theme::avatar(c.title, c.id, av, photo, c.online));
    if (c.unread > 0) {
        const QString n = c.unread > 99 ? QStringLiteral("99+") : QString::number(c.unread);
        QFont f = opt.font;
        f.setBold(true);
        f.setPixelSize(11);
        const int w = qMax(20, QFontMetrics(f).horizontalAdvance(n) + 10);
        const QRect b(ar.right() - w + 8, ar.top() - 5, w, 20);
        p->setPen(QPen(Theme::bg(), 2));
        p->setBrush(c.muted ? Theme::line() : Theme::accent());
        p->drawRoundedRect(b, Theme::rad(10), Theme::rad(10));
        p->setPen(c.muted ? Theme::text() : Theme::onAccent());
        p->setFont(f);
        p->drawText(b, Qt::AlignCenter, n);
    }
    p->restore();
}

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
        p->drawRoundedRect(card, Theme::rad(12), Theme::rad(12));
    } else if (opt.state & QStyle::State_MouseOver) {
        p->setPen(Qt::NoPen);
        p->setBrush(QColor(255, 255, 255, 14));
        p->drawRoundedRect(card, Theme::rad(12), Theme::rad(12));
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
        p->drawRoundedRect(b, Theme::rad(6), Theme::rad(6));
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
