import 'package:flutter/material.dart';
import 'package:flutter_svg/flutter_svg.dart';

/// Linda "Light Colourful" design — the same palette as the PWA
/// (backend/static/style.css): a smooth pastel flow (sky blue ->
/// periwinkle -> lavender -> lilac-rose -> peach -> warm cream), soft
/// ambient glows, glossy translucent white glass bubbles, gradient
/// accents, dark navy text. Light throughout.
///
/// v0.5: every icon is a custom hand-drawn SVG path (assets/icons/),
/// drawn for this app — no Material Icons, no icon fonts, no emoji.
/// The same paths are inlined in the PWA.
class LindaTheme {
  LindaTheme._();

  static const Color text = Color(0xFF1E2A4A);
  static const Color muted = Color(0xFF5F6F92);
  static const Color accent = Color(0xFF7C6CF0);
  static const Color green = Color(0xFF16A34A);
  static const Color danger = Color(0xFFDC2626);
  static const Color amber = Color(0xFFB45309);

  /// Page background: sky -> periwinkle -> lavender -> lilac-rose ->
  /// peach -> warm cream.
  static const LinearGradient bgGradient = LinearGradient(
    begin: Alignment.topLeft,
    end: Alignment.bottomRight,
    colors: [
      Color(0xFFD6ECFD),
      Color(0xFFDDE6FD),
      Color(0xFFE9E1FC),
      Color(0xFFF6E3F2),
      Color(0xFFFDE7D3),
      Color(0xFFFDF0D8),
    ],
  );

  /// Accent gradient: sky -> violet -> orange (logo, send button).
  static const LinearGradient accentGradient = LinearGradient(
    begin: Alignment.topLeft,
    end: Alignment.bottomRight,
    colors: [Color(0xFF38BDF8), Color(0xFFA78BFA), Color(0xFFFB923C)],
  );

  /// User chat bubble gradient — rich blue (premium), white text.
  static const LinearGradient userBubbleGradient = LinearGradient(
    begin: Alignment.topLeft,
    end: Alignment.bottomRight,
    colors: [Color(0xFF5B8DEF), Color(0xFF7C6CF0)],
  );

  static const Color agentBubble = Color(0xD1FFFFFF);
  static const Color glass = Color(0x9EFFFFFF);
  static const Color glassStrong = Color(0xDBFFFFFF);

  // ---- Dark mode palette (same pastel idea, deep navy night) ----
  static const Color darkText = Color(0xFFE8ECF7);
  static const Color darkMuted = Color(0xFF9AA7C9);
  static const Color darkAgentBubble = Color(0xCC232C4E);
  static const Color darkGlass = Color(0xA31E2748);
  static const Color darkGlassStrong = Color(0xDB232C4E);
  static const Color darkSheet = Color(0xF21E2748);
  static const Color darkInputFill = Color(0xFF1B2340);
  static const Color darkBorder = Color(0xFF35406B);
  static const Color darkCard = Color(0xDB232C4E);

  /// Page background in dark mode: deep navy -> indigo -> plum -> dusk.
  static const LinearGradient darkBgGradient = LinearGradient(
    begin: Alignment.topLeft,
    end: Alignment.bottomRight,
    colors: [
      Color(0xFF0B1226),
      Color(0xFF141B3D),
      Color(0xFF1E2148),
      Color(0xFF2A2140),
      Color(0xFF3A2B33),
      Color(0xFF2B2118),
    ],
  );

  /// Brightness-aware helpers — call from build() so every surface
  /// (scaffold, app bar, bubbles, panels, composer) follows the mode.
  static bool isDark(BuildContext context) =>
      Theme.of(context).brightness == Brightness.dark;

  static Color textFor(BuildContext context) =>
      isDark(context) ? darkText : text;

  static Color mutedFor(BuildContext context) =>
      isDark(context) ? darkMuted : muted;

  static Color glassFor(BuildContext context) =>
      isDark(context) ? darkGlass : glass;

  static Color glassStrongFor(BuildContext context) =>
      isDark(context) ? darkGlassStrong : glassStrong;

  static Color agentBubbleFor(BuildContext context) =>
      isDark(context) ? darkAgentBubble : agentBubble;

  static Color sheetFor(BuildContext context) =>
      isDark(context) ? darkSheet : const Color(0xF2FFFFFF);

  static Color inputFillFor(BuildContext context) =>
      isDark(context) ? darkInputFill : Colors.white;

  static Color borderFor(BuildContext context) =>
      isDark(context) ? darkBorder : Colors.white;

  static Color fieldBorderFor(BuildContext context) =>
      isDark(context) ? darkBorder : const Color(0xFFDBE4F5);

  /// Soft premium shadow used by glass cards / bubbles / composer.
  static List<BoxShadow> glassShadow(BuildContext context) => [
    BoxShadow(
      color: isDark(context)
          ? const Color(0x40000000)
          : const Color(0x145A6EA0),
      blurRadius: 2,
      offset: const Offset(0, 1),
    ),
    BoxShadow(
      color: isDark(context)
          ? const Color(0x33000000)
          : const Color(0x265A6EA0),
      blurRadius: 20,
      offset: const Offset(0, 6),
    ),
  ];

  /// Glass card surface: translucent fill, hairline border, soft
  /// shadow, generous radius. One place so every screen's cards
  /// (chat, settings, connections, browser) read as one design.
  static BoxDecoration glassDecoration(
    BuildContext context, {
    double radius = 18,
    bool strong = true,
    bool accentBorder = false,
  }) {
    return BoxDecoration(
      color: strong ? glassStrongFor(context) : glassFor(context),
      borderRadius: BorderRadius.circular(radius),
      border: Border.all(
        color: accentBorder ? accent : borderFor(context),
        width: accentBorder ? 1.5 : 0.75,
      ),
      boxShadow: glassShadow(context),
    );
  }

  /// Chat text size for the three Settings options (same sizes as the
  /// PWA: small 13.5, medium 15, large 17.5). The bubble text uses
  /// this; everything else keeps the theme's default sizes.
  static double chatFontSize(String size) {
    switch (size) {
      case 'small':
        return 13.5;
      case 'large':
        return 17.5;
      default:
        return 15;
    }
  }

  static ThemeData light() {
    return ThemeData(
      useMaterial3: true,
      brightness: Brightness.light,
      scaffoldBackgroundColor: Colors.transparent,
      colorScheme: const ColorScheme.light(
        primary: accent,
        secondary: Color(0xFFA78BFA),
        surface: Colors.white,
        error: danger,
        onPrimary: Colors.white,
        onSurface: text,
      ),
      textTheme: const TextTheme(
        bodyMedium: TextStyle(color: text, fontSize: 15, height: 1.45),
        bodySmall: TextStyle(color: muted, fontSize: 13),
        titleLarge: TextStyle(
          color: text,
          fontSize: 19,
          fontWeight: FontWeight.w800,
          letterSpacing: -0.3,
          height: 1.2,
        ),
        titleMedium: TextStyle(
          color: text,
          fontSize: 15,
          fontWeight: FontWeight.w700,
        ),
      ),
      appBarTheme: const AppBarTheme(
        backgroundColor: Colors.transparent,
        elevation: 0,
        scrolledUnderElevation: 0,
        centerTitle: false,
        titleTextStyle: TextStyle(
          color: text,
          fontSize: 18,
          fontWeight: FontWeight.w700,
        ),
        iconTheme: IconThemeData(color: text),
      ),
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: Colors.white,
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: const BorderSide(color: Color(0xFFDBE4F5)),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: const BorderSide(color: Color(0xFFDBE4F5)),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: const BorderSide(color: accent, width: 1.5),
        ),
        contentPadding: const EdgeInsets.symmetric(
          horizontal: 12,
          vertical: 12,
        ),
      ),
      filledButtonTheme: FilledButtonThemeData(
        style: FilledButton.styleFrom(
          backgroundColor: accent,
          foregroundColor: Colors.white,
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(12),
          ),
          padding: const EdgeInsets.symmetric(vertical: 14),
        ),
      ),
      cardTheme: CardThemeData(
        color: glassStrong,
        elevation: 2,
        shadowColor: const Color(0x235A6EA0),
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(18),
          side: const BorderSide(color: Colors.white, width: 0.75),
        ),
      ),
      chipTheme: ChipThemeData(
        backgroundColor: glassStrong,
        side: const BorderSide(color: Colors.white, width: 0.75),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(999)),
        labelStyle: const TextStyle(
          color: text,
          fontSize: 13,
          fontWeight: FontWeight.w600,
        ),
        padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
      ),
      outlinedButtonTheme: OutlinedButtonThemeData(
        style: OutlinedButton.styleFrom(
          foregroundColor: accent,
          side: const BorderSide(color: Color(0xFFC7D2FE)),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(12),
          ),
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 11),
          textStyle: const TextStyle(fontWeight: FontWeight.w600),
        ),
      ),
      textButtonTheme: TextButtonThemeData(
        style: TextButton.styleFrom(
          foregroundColor: accent,
          textStyle: const TextStyle(fontWeight: FontWeight.w600),
        ),
      ),
      dividerTheme: const DividerThemeData(
        color: Color(0xFFE3EAF8),
        thickness: 0.75,
        space: 1,
      ),
      dialogTheme: DialogThemeData(
        backgroundColor: const Color(0xF7FFFFFF),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(22)),
        titleTextStyle: const TextStyle(
          color: text,
          fontSize: 17,
          fontWeight: FontWeight.w800,
          letterSpacing: -0.2,
        ),
      ),
      snackBarTheme: SnackBarThemeData(
        backgroundColor: const Color(0xFF232C4E),
        contentTextStyle: const TextStyle(color: Colors.white, fontSize: 13.5),
        behavior: SnackBarBehavior.floating,
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
      ),
      bottomSheetTheme: const BottomSheetThemeData(
        backgroundColor: Colors.transparent,
      ),
    );
  }

  static ThemeData dark() {
    return ThemeData(
      useMaterial3: true,
      brightness: Brightness.dark,
      scaffoldBackgroundColor: Colors.transparent,
      colorScheme: const ColorScheme.dark(
        primary: accent,
        secondary: Color(0xFFA78BFA),
        surface: darkCard,
        error: danger,
        onPrimary: Colors.white,
        onSurface: darkText,
      ),
      textTheme: const TextTheme(
        bodyMedium: TextStyle(color: darkText, fontSize: 15, height: 1.45),
        bodySmall: TextStyle(color: darkMuted, fontSize: 13),
        titleLarge: TextStyle(
          color: darkText,
          fontSize: 19,
          fontWeight: FontWeight.w800,
          letterSpacing: -0.3,
          height: 1.2,
        ),
        titleMedium: TextStyle(
          color: darkText,
          fontSize: 15,
          fontWeight: FontWeight.w700,
        ),
      ),
      appBarTheme: const AppBarTheme(
        backgroundColor: Colors.transparent,
        elevation: 0,
        scrolledUnderElevation: 0,
        centerTitle: false,
        titleTextStyle: TextStyle(
          color: darkText,
          fontSize: 18,
          fontWeight: FontWeight.w700,
        ),
        iconTheme: IconThemeData(color: darkText),
      ),
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: darkInputFill,
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: const BorderSide(color: darkBorder),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: const BorderSide(color: darkBorder),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: const BorderSide(color: accent, width: 1.5),
        ),
        contentPadding: const EdgeInsets.symmetric(
          horizontal: 12,
          vertical: 12,
        ),
      ),
      filledButtonTheme: FilledButtonThemeData(
        style: FilledButton.styleFrom(
          backgroundColor: accent,
          foregroundColor: Colors.white,
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(12),
          ),
          padding: const EdgeInsets.symmetric(vertical: 14),
        ),
      ),
      cardTheme: CardThemeData(
        color: darkCard,
        elevation: 2,
        shadowColor: const Color(0x40000000),
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(18),
          side: const BorderSide(color: darkBorder, width: 0.75),
        ),
      ),
      chipTheme: ChipThemeData(
        backgroundColor: darkGlassStrong,
        side: const BorderSide(color: darkBorder, width: 0.75),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(999)),
        labelStyle: const TextStyle(
          color: darkText,
          fontSize: 13,
          fontWeight: FontWeight.w600,
        ),
        padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
      ),
      outlinedButtonTheme: OutlinedButtonThemeData(
        style: OutlinedButton.styleFrom(
          foregroundColor: const Color(0xFFB7ACFF),
          side: const BorderSide(color: darkBorder),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(12),
          ),
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 11),
          textStyle: const TextStyle(fontWeight: FontWeight.w600),
        ),
      ),
      textButtonTheme: TextButtonThemeData(
        style: TextButton.styleFrom(
          foregroundColor: const Color(0xFFB7ACFF),
          textStyle: const TextStyle(fontWeight: FontWeight.w600),
        ),
      ),
      dividerTheme: const DividerThemeData(
        color: darkBorder,
        thickness: 0.75,
        space: 1,
      ),
      dialogTheme: DialogThemeData(
        backgroundColor: darkCard,
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(22)),
        titleTextStyle: const TextStyle(
          color: darkText,
          fontSize: 17,
          fontWeight: FontWeight.w800,
          letterSpacing: -0.2,
        ),
      ),
      bottomSheetTheme: const BottomSheetThemeData(
        backgroundColor: Colors.transparent,
      ),
      snackBarTheme: SnackBarThemeData(
        backgroundColor: const Color(0xFF2A3358),
        contentTextStyle: const TextStyle(color: darkText, fontSize: 13.5),
        behavior: SnackBarBehavior.floating,
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
      ),
    );
  }
}

/// Full-screen pastel gradient + soft colour glows, matching the PWA.
class LindaBackground extends StatelessWidget {
  const LindaBackground({required this.child, super.key});

  final Widget child;

  @override
  Widget build(BuildContext context) {
    final dark = LindaTheme.isDark(context);
    return Container(
      decoration: BoxDecoration(
        gradient: dark ? LindaTheme.darkBgGradient : LindaTheme.bgGradient,
      ),
      child: Stack(
        children: [
          Positioned(
            top: -60,
            right: -40,
            child: Container(
              width: 220,
              height: 220,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                color: dark ? const Color(0x2EFBBF24) : const Color(0x47FBBF24),
                boxShadow: [
                  BoxShadow(
                    color: dark
                        ? const Color(0x2EFBBF24)
                        : const Color(0x47FBBF24),
                    blurRadius: 60,
                    spreadRadius: 30,
                  ),
                ],
              ),
            ),
          ),
          Positioned(
            bottom: -40,
            left: -60,
            child: Container(
              width: 240,
              height: 240,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                color: dark ? const Color(0x3338BDF8) : const Color(0x4D38BDF8),
                boxShadow: [
                  BoxShadow(
                    color: dark
                        ? const Color(0x3338BDF8)
                        : const Color(0x4D38BDF8),
                    blurRadius: 60,
                    spreadRadius: 30,
                  ),
                ],
              ),
            ),
          ),
          Positioned(
            top: MediaQuery.of(context).size.height * 0.45,
            right: -90,
            child: Container(
              width: 220,
              height: 220,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                color: dark ? const Color(0x28A78BFA) : const Color(0x3DA78BFA),
                boxShadow: [
                  BoxShadow(
                    color: dark
                        ? const Color(0x28A78BFA)
                        : const Color(0x3DA78BFA),
                    blurRadius: 60,
                    spreadRadius: 30,
                  ),
                ],
              ),
            ),
          ),
          child,
        ],
      ),
    );
  }
}

/// A glass card with the premium surface (see
/// [LindaTheme.glassDecoration]) and a gentle entrance: it fades
/// and rises a few pixels once when it first appears. The
/// animation is one-shot, so it never keeps the frame clock busy.
class LindaGlassCard extends StatelessWidget {
  const LindaGlassCard({
    required this.child,
    this.padding = const EdgeInsets.all(14),
    this.margin,
    this.radius = 18,
    super.key,
  });

  final Widget child;
  final EdgeInsetsGeometry padding;
  final EdgeInsetsGeometry? margin;
  final double radius;

  @override
  Widget build(BuildContext context) {
    final reduceMotion = MediaQuery.of(context).disableAnimations;
    final card = Container(
      margin: margin,
      padding: padding,
      decoration: LindaTheme.glassDecoration(context, radius: radius),
      child: child,
    );
    if (reduceMotion) return card;
    return TweenAnimationBuilder<double>(
      tween: Tween(begin: 0, end: 1),
      duration: const Duration(milliseconds: 320),
      curve: Curves.easeOutCubic,
      builder: (context, t, child) => Opacity(
        opacity: t,
        child: Transform.translate(
          offset: Offset(0, 8 * (1 - t)),
          child: child,
        ),
      ),
      child: card,
    );
  }
}

/// A custom hand-drawn Linda icon (v0.5) — an SVG asset from
/// assets/icons/, drawn for this app. No Material Icons, no emoji.
/// The same paths are inlined in the PWA (backend/static/).
///
/// With no [color], the icon renders with its own gradient (or its
/// built-in colours for check/error/skip). With [color] set, the whole
/// glyph is tinted that colour — used for white glyphs on gradient/red
/// buttons and for muted unselected tab icons.
class LindaIcon extends StatelessWidget {
  const LindaIcon(this.name, {this.size = 22, this.color, super.key});

  /// Icon file name without extension, e.g. 'mic', 'speaker', 'gear'.
  final String name;

  final double size;

  final Color? color;

  @override
  Widget build(BuildContext context) {
    return SvgPicture.asset(
      'assets/icons/$name.svg',
      width: size,
      height: size,
      colorFilter: color == null
          ? null
          : ColorFilter.mode(color!, BlendMode.srcIn),
    );
  }
}

/// The Linda app icon (assets/icon.png — the same artwork as the
/// launcher icon), rounded to match the PWA header logo.
class LindaLogo extends StatelessWidget {
  const LindaLogo({this.size = 38, super.key});

  final double size;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: size,
      height: size,
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(size * 0.32),
        boxShadow: [
          BoxShadow(
            color: LindaTheme.accent.withValues(alpha: 0.35),
            blurRadius: 12,
            offset: const Offset(0, 4),
          ),
        ],
      ),
      child: ClipRRect(
        borderRadius: BorderRadius.circular(size * 0.32),
        child: Image.asset(
          'assets/icon.png',
          width: size,
          height: size,
          fit: BoxFit.cover,
        ),
      ),
    );
  }
}
