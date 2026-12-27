package com.tioxsit.launcher

import android.content.Context
import android.graphics.drawable.GradientDrawable
import android.view.Gravity
import android.view.View
import android.widget.FrameLayout
import android.widget.ImageView

// Аватарка аккаунта: призрак-талисман на цветной подложке. Лицо у призрака прозрачное — через него виден цвет подложки.
// Цвет «выпадает» случайно (бросок из номера аккаунта: у одного аккаунта он всегда один и тот же, в Windows и Linux — тот же),
// выбрать или поменять его нельзя; у цветов разная редкость. Те же 8 цветов и шансы, что в Windows- и Linux-лаунчерах.
object AvatarArt {
    class P(val a: Int, val b: Int, val name: String, val weight: Int)

    val palettes = listOf(
        P(0xFF00BF63.toInt(), 0xFF7CFFB2.toInt(), "Зелёный", 18), P(0xFFF5C542.toInt(), 0xFFFFE9A3.toInt(), "Жёлтый", 14),
        P(0xFFFF8A3D.toInt(), 0xFFFFD08A.toInt(), "Оранжевый", 14), P(0xFFFF4D8D.toInt(), 0xFFFFA3C4.toInt(), "Розовый", 14),
        P(0xFF14B8A6.toInt(), 0xFF86EFAC.toInt(), "Бирюзовый", 12), P(0xFF22D3EE.toInt(), 0xFFA5F3FC.toInt(), "Голубой", 12),
        P(0xFFFF3131.toInt(), 0xFFFF8F6B.toInt(), "Красный", 10), P(0xFF12071F.toInt(), 0xFF3B1A6B.toInt(), "Тёмный", 6),
    )

    /** Какая подложка выпала аккаунту: бросок 0–99 (FNV-1a от номера), дальше по накопленным шансам. */
    fun styleOf(a: Account): Int {
        val key = if (a.id.isNotEmpty()) a.id else a.name
        var h = 2166136261L
        for (c in key) h = ((h xor c.code.toLong()) * 16777619L) and 0xFFFFFFFFL
        val roll = (h % 100).toInt()
        var acc = 0
        for (i in palettes.indices) { acc += palettes[i].weight; if (roll < acc) return i }
        return palettes.size - 1
    }

    fun rarity(style: Int): String = palettes[style].weight.let { if (it >= 14) "обычный" else if (it >= 10) "необычный" else "редкий" }

    fun view(ctx: Context, a: Account, sizeDp: Int): View {
        val d = ctx.resources.displayMetrics.density
        val px = (sizeDp * d + 0.5f).toInt()
        val p = palettes[styleOf(a)]
        return FrameLayout(ctx).apply {
            layoutParams = android.widget.LinearLayout.LayoutParams(px, px)
            background = GradientDrawable(GradientDrawable.Orientation.TL_BR, intArrayOf(p.a, p.b)).apply { shape = GradientDrawable.OVAL }
            addView(ImageView(ctx).apply {
                setImageResource(R.drawable.ghostface)
                scaleType = ImageView.ScaleType.FIT_CENTER
            }, FrameLayout.LayoutParams((px * 0.82f).toInt(), (px * 0.82f).toInt(), Gravity.CENTER).apply { topMargin = (px * 0.04f).toInt() })
        }
    }
}
