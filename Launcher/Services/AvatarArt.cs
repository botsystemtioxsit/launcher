using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;

namespace BattleLauncher;

// Аватарка аккаунта: призрак-талисман на цветной подложке (градиент). Лицо у призрака прозрачное — через него виден цвет подложки,
// поэтому у каждого аккаунта призрак выглядит по-своему. Цвет «выпадает» случайно (по номеру аккаунта: у одного аккаунта он всегда
// один и тот же, на любом устройстве и в Linux-лаунчере тоже), выбрать или поменять его нельзя; у разных цветов разная редкость.
// У того, кто не вошёл в аккаунт, аватарки нет совсем.
static class AvatarArt
{
    // пары цветов (от — до): призрак фиолетовый, подложки подобраны так, чтобы он везде был виден
    // Weight — шанс выпадения в процентах (в сумме 100); те же числа в Linux-лаунчере (AVATAR_PALETTES)
    public static readonly (string A, string B, string Name, int Weight)[] Palettes =
    {
        ("#00BF63", "#7CFFB2", "Зелёный", 18), ("#F5C542", "#FFE9A3", "Жёлтый", 14), ("#FF8A3D", "#FFD08A", "Оранжевый", 14), ("#FF4D8D", "#FFA3C4", "Розовый", 14),
        ("#14B8A6", "#86EFAC", "Бирюзовый", 12), ("#22D3EE", "#A5F3FC", "Голубой", 12), ("#FF3131", "#FF8F6B", "Красный", 10), ("#12071F", "#3B1A6B", "Тёмный", 6),
    };

    /// Какая подложка «выпала» этому аккаунту: бросок 0–99 из номера аккаунта (FNV-1a), дальше по весам. Одинаков при каждом запуске.
    public static int StyleOf(Account a)
    {
        uint h = 2166136261;
        foreach (var c in a.Id.Length > 0 ? a.Id : a.Name) h = unchecked((h ^ c) * 16777619);
        var roll = (int)(h % 100);
        var acc = 0;
        for (var i = 0; i < Palettes.Length; i++) { acc += Palettes[i].Weight; if (roll < acc) return i; }
        return Palettes.Length - 1;
    }

    /// «Обычный», «необычный» или «редкий» цвет — по шансу выпадения
    public static string Rarity(int style) => Palettes[style].Weight >= 14 ? "обычный" : Palettes[style].Weight >= 10 ? "необычный" : "редкий";

    static Color C(string hex) => (Color)ColorConverter.ConvertFromString(hex);

    public static Brush Gradient(int style)
    {
        var p = Palettes[Math.Clamp(style, 0, Palettes.Length - 1)];
        var b = new LinearGradientBrush(C(p.A), C(p.B), new Point(0, 0), new Point(1, 1));
        b.Freeze();
        return b;
    }

    static BitmapImage? ghost;
    static BitmapImage? Ghost()
    {
        if (ghost != null) return ghost;
        using var st = typeof(AvatarArt).Assembly.GetManifestResourceStream("logo/ghostface.png");
        if (st == null) return null;
        var bi = new BitmapImage();
        bi.BeginInit(); bi.CacheOption = BitmapCacheOption.OnLoad; bi.StreamSource = st; bi.EndInit(); bi.Freeze();
        return ghost = bi;
    }

    public static FrameworkElement Make(Account a, double size)
    {
        var root = Make(StyleOf(a), size);
        if (Ghost() == null && root is Grid g)       // картинки нет (не должно случаться) — как раньше, первые буквы
            g.Children.Add(new TextBlock { Text = a.Initials, Foreground = Brushes.White, FontWeight = FontWeights.Bold, FontSize = size * 0.4, HorizontalAlignment = HorizontalAlignment.Center, VerticalAlignment = VerticalAlignment.Center });
        return root;
    }

    public static FrameworkElement Make(int style, double size)
    {
        var root = new Grid { Width = size, Height = size, Clip = new EllipseGeometry(new Rect(0, 0, size, size)), SnapsToDevicePixels = false };
        root.Children.Add(new Border { Background = Gradient(style) });
        var g = Ghost();
        if (g != null)
            root.Children.Add(new Image { Source = g, Width = size * 0.82, Height = size * 0.82, Stretch = Stretch.Uniform, HorizontalAlignment = HorizontalAlignment.Center, VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, size * 0.04, 0, 0) });
        RenderOptions.SetBitmapScalingMode(root, BitmapScalingMode.HighQuality);
        return root;
    }
}
