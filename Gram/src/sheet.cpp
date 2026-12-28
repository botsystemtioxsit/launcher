#include "sheet.h"
#include "emoji.h"
#include "kinetic.h"
#include "mobile.h"
#include "prefs.h"
#include "theme.h"
#include <QApplication>
#include <QEventLoop>
#include <QKeyEvent>
#include <QMouseEvent>
#include <QPainter>
#include <QPainterPath>
#include <QPointer>
#include <QVariantAnimation>
#include <QWheelEvent>

namespace {
struct Row {
    QAction *act = nullptr;
    QString text;
    bool sep = false, enabled = true, checked = false;
    QMenu *sub = nullptr;
};

class SheetView : public QWidget {
    Q_OBJECT
public:
    SheetView(QWidget *win, const QVector<Row> &rows, const SheetHeader *h) : QWidget(win), rows_(rows) {
        if (h) { head_ = *h; left_ = true; }
        setFocusPolicy(Qt::StrongFocus);
        setAttribute(Qt::WA_DeleteOnClose, false);
        kin_ = new Kinetic(Qt::Vertical, this);
        connect(kin_, &Kinetic::changed, this, qOverload<>(&QWidget::update));
        connect(kin_, &Kinetic::settled, this, qOverload<>(&QWidget::update));
        win->installEventFilter(this);
        // Пока панель выезжает, всё окно под ней не меняется — запоминаем его одной картинкой и рисуем её как фон панели. Тогда Qt не
        // перерисовывает всё окно под прозрачной панелью на каждом кадре анимации (на телефоне это было главной причиной рваного выезда).
        snap_ = win->grab();
        setAttribute(Qt::WA_OpaquePaintEvent);
        setGeometry(win->rect());
        layoutPanel();
        raise();
        show();
        setFocus();
        anim_ = new QVariantAnimation(this);
        anim_->setStartValue(0.0);
        anim_->setEndValue(1.0);
        anim_->setDuration(Prefs::i().light() ? 1 : 170);
        anim_->setEasingCurve(QEasingCurve::OutCubic);
        connect(anim_, &QVariantAnimation::valueChanged, this, [this](const QVariant &v) { t_ = v.toReal(); update(); });
        anim_->start();
    }
    QAction *chosen = nullptr;
    QMenu *sub = nullptr;
signals:
    void done();
protected:
    bool eventFilter(QObject *o, QEvent *e) override {
        if (e->type() == QEvent::Resize && o == parent()) { setGeometry(static_cast<QWidget *>(parent())->rect()); layoutPanel(); update(); }
        return false;
    }
    void keyPressEvent(QKeyEvent *e) override {
        if (e->key() == Qt::Key_Back || e->key() == Qt::Key_Escape) { emit done(); return; }
        QWidget::keyPressEvent(e);
    }
    void mousePressEvent(QMouseEvent *e) override {
        const QPoint p = e->position().toPoint();
        if (!panel_.contains(p)) { outside_ = true; return; }
        outside_ = false;
        pressRow_ = rowAt(p);
        kin_->press(p);
        update();
    }
    void mouseMoveEvent(QMouseEvent *e) override {
        if (outside_) return;
        kin_->move(e->position().toPoint());
        if (kin_->dragging() && pressRow_ >= 0) { pressRow_ = -1; update(); }
    }
    void mouseReleaseEvent(QMouseEvent *e) override {
        const QPoint p = e->position().toPoint();
        if (outside_) { outside_ = false; if (!panel_.contains(p)) emit done(); return; }
        const bool tap = kin_->release(p);
        const int row = pressRow_;
        pressRow_ = -1;
        update();
        if (!tap || row < 0 || rowAt(p) != row) return;
        const Row &r = rows_[row];
        if (r.sep || !r.enabled) return;
        if (r.sub) { sub = r.sub; emit done(); return; }
        chosen = r.act;
        emit done();
    }
    void wheelEvent(QWheelEvent *e) override { kin_->wheel(e->angleDelta().y() / 120.0 * 60); }
    void resizeEvent(QResizeEvent *) override { layoutPanel(); }
    void paintEvent(QPaintEvent *) override {
        QPainter p(this);
        if (!snap_.isNull()) p.drawPixmap(rect(), snap_); else p.fillRect(rect(), Theme::bg());
        p.setRenderHint(QPainter::Antialiasing);
        p.fillRect(rect(), QColor(0, 0, 0, int(165 * t_)));
        const QPoint shift = left_ ? QPoint(-int((1 - t_) * (panel_.width() + 20)), 0) : QPoint(0, int((1 - t_) * (panel_.height() + 20)));
        p.save();
        p.translate(shift);
        QPainterPath shape;
        const qreal rad = Theme::rad(left_ ? 0 : 26);
        if (left_) {                                           // слева: скруглены только правые углы
            shape.addRoundedRect(QRectF(panel_).adjusted(-30, 0, 0, 0), Theme::rad(26), Theme::rad(26));
            QPainterPath cut; cut.addRect(QRectF(panel_).adjusted(-60, -2, 0, 2));
            shape = shape.intersected(cut);
        } else shape.addRoundedRect(QRectF(panel_), rad, rad);
        p.fillPath(shape, QColor("#180B2C"));
        p.setClipPath(shape);
        int y0 = panel_.top();
        if (left_) {                                           // шапка как в Telegram: градиент, аватар, имя и номер
            const QRect hr(panel_.left(), panel_.top(), panel_.width(), headH_);
            QLinearGradient g(hr.topLeft(), hr.bottomRight());
            g.setColorAt(0, Theme::accent().darker(260));
            g.setColorAt(1, Theme::purple().darker(170));
            p.fillRect(hr, g);
            if (!head_.avatar.isNull()) p.drawPixmap(hr.left() + 20, hr.top() + 28, head_.avatar);
            QFont f = font();
            f.setPixelSize(17);
            f.setWeight(QFont::DemiBold);
            p.setFont(f);
            p.setPen(Qt::white);
            p.drawText(QRect(hr.left() + 20, hr.top() + 100, hr.width() - 40, 24), Qt::AlignLeft | Qt::AlignVCenter,
                       QFontMetrics(f).elidedText(head_.name, Qt::ElideRight, hr.width() - 40));
            QFont sf = font();
            sf.setPixelSize(13);
            p.setFont(sf);
            p.setPen(QColor(255, 255, 255, 170));
            p.drawText(QRect(hr.left() + 20, hr.top() + 124, hr.width() - 40, 20), Qt::AlignLeft | Qt::AlignVCenter, head_.sub);
            y0 = hr.bottom() + 1;
        }
        // строки
        const QRect area(panel_.left(), y0, panel_.width(), panel_.bottom() - y0 + 1);
        p.setClipRect(area);
        p.setClipPath(shape.intersected([&] { QPainterPath a; a.addRect(QRectF(area)); return a; }()));
        const int off = qRound(kin_->offset());
        int y = area.top() + kTop - off;
        QFont tf = font();
        tf.setPixelSize(16);
        for (int i = 0; i < rows_.size(); ++i) {
            const Row &r = rows_[i];
            const int h = r.sep ? kSepH : kRowH;
            if (y + h >= area.top() && y <= area.bottom()) {
                if (r.sep) {
                    p.setPen(QColor(255, 255, 255, 28));
                    p.drawLine(area.left() + 18, y + h / 2, area.right() - 18, y + h / 2);
                } else {
                    if (i == pressRow_) { p.setPen(Qt::NoPen); p.setBrush(QColor(255, 255, 255, 26)); p.drawRect(QRect(area.left(), y, area.width(), h)); }
                    int tx = area.left() + 20;
                    const QIcon ic = r.act ? r.act->icon() : QIcon();
                    if (!ic.isNull()) { p.drawPixmap(tx, y + (h - 24) / 2, ic.pixmap(24, 24)); tx += 40; }
                    p.setFont(tf);
                    p.setPen(r.enabled ? Theme::text() : Theme::muted());
                    const int rw = area.right() - 24 - tx - (r.sub ? 22 : 0) - (r.checked ? 26 : 0);
                    p.drawText(QRect(tx, y, rw, h), Qt::AlignLeft | Qt::AlignVCenter, QFontMetrics(tf).elidedText(r.text, Qt::ElideRight, rw));
                    if (r.checked) p.drawPixmap(area.right() - 24 - 22, y + (h - 18) / 2, Icons::pixmap("check", 18, Theme::accent()));
                    if (r.sub) { p.setPen(Theme::muted()); p.drawText(QRect(area.right() - 40, y, 24, h), Qt::AlignCenter, "›"); }
                }
            }
            y += h;
        }
        p.restore();
    }
private:
    static constexpr int kRowH = 54, kSepH = 14, kTop = 8;
    QVector<Row> rows_;
    SheetHeader head_;
    bool left_ = false, outside_ = false;
    QRect panel_;
    int headH_ = 160, pressRow_ = -1;
    qreal t_ = 0;
    Kinetic *kin_;
    QVariantAnimation *anim_ = nullptr;
    QPixmap snap_;                 // окно под панелью на момент открытия

    int contentH() const {
        int h = kTop * 2;
        for (const Row &r : rows_) h += r.sep ? kSepH : kRowH;
        return h;
    }
    void layoutPanel() {
        const int W = width(), H = height();
        if (left_) {
            const int pw = qMin(int(W * 0.86), 360);
            panel_ = QRect(0, 0, pw, H);
            kin_->setMax(contentH() - (H - headH_));
        } else {
            const int pw = qMin(W - 16, 560);
            const int ph = qMin(contentH(), int(H * 0.74));
            panel_ = QRect((W - pw) / 2, H - ph - 10, pw, ph);
            kin_->setMax(contentH() - ph);
        }
    }
    int rowAt(const QPoint &p) const {
        const int top = left_ ? headH_ : panel_.top();
        int y = top + kTop - qRound(kin_->offset());
        if (p.y() < top) return -1;
        for (int i = 0; i < rows_.size(); ++i) {
            const int h = rows_[i].sep ? kSepH : kRowH;
            if (p.y() >= y && p.y() < y + h) return rows_[i].sep ? -1 : i;
            y += h;
        }
        return -1;
    }
};

QVector<Row> rowsOf(QMenu *m) {
    QVector<Row> v;
    for (QAction *a : m->actions()) {
        if (!a->isVisible()) continue;
        Row r;
        r.act = a;
        r.sep = a->isSeparator();
        r.text = a->text().remove('&');
        r.enabled = a->isEnabled();
        r.checked = a->isCheckable() && a->isChecked();
        r.sub = a->menu();
        if (r.sep && !v.isEmpty() && v.last().sep) continue;
        v.push_back(r);
    }
    while (!v.isEmpty() && v.last().sep) v.removeLast();
    return v;
}
}

#include "sheet.moc"

QAction *sheetExec(QMenu *menu, QWidget *anchor, const SheetHeader *header) {
    if (!menu || !anchor || !anchor->window()) return nullptr;
    for (;;) {
        QPointer<SheetView> v = new SheetView(anchor->window(), rowsOf(menu), header);
        QEventLoop loop;
        QObject::connect(v, &SheetView::done, &loop, &QEventLoop::quit);
        QObject::connect(v, &QObject::destroyed, &loop, &QEventLoop::quit);
        loop.exec();
        QAction *chosen = v ? v->chosen : nullptr;
        QMenu *sub = v ? v->sub : nullptr;
        if (v) { v->hide(); v->deleteLater(); }
        if (sub) {                                              // пункт с подменю: показываем вложенную панель, «назад» возвращает сюда
            if (QAction *a = sheetExec(sub, anchor)) return a;
            continue;
        }
        return chosen;
    }
}
