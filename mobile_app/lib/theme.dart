import 'package:flutter/material.dart';
import 'package:flutter_svg/flutter_svg.dart';

/// Linda premium emerald + gold design — the same palette as the PWA
/// (backend/static/style.css) and matched to Linda's real logo: deep
/// emerald, warm ivory, restrained gold edges, readable glass surfaces
/// and matching emerald chat bubbles.
///
/// v0.5: every icon is a custom hand-drawn SVG path (assets/icons/),
/// drawn for this app — no Material Icons, no icon fonts, no emoji.
/// The same paths are inlined in the PWA.
class LindaTheme {
  LindaTheme._();

  static const Color text = Color(0xFF12352B);
  static const Color muted = Color(0xFF527064);
  static const Color accent = Color(0xFF047857);
  static const Color green = Color(0xFF059669);
  static const Color gold = Color(0xFFB45309);
  static const Color goldSoft = Color(0xFFD4AF37);
  static const Color danger = Color(0xFFDC2626);
  static const Color amber = Color(0xFFB45309);

  /// Page background: pale emerald -> warm ivory -> soft gold.
  static const LinearGradient bgGradient = LinearGradient(
    begin: Alignment.topLeft,
    end: Alignment.bottomRight,
    colors: [
      Color(0xFFEEF8F1),
      Color(0xFFE2F2E7),
      Color(0xFFF7EFDA),
      Color(0xFFE8F5EE),
      Color(0xFFFFF8E6),
    ],
  );

  /// Accent gradient: deep emerald -> emerald -> gold (send button).
  static const LinearGradient accentGradient = LinearGradient(
    begin: Alignment.topLeft,
    end: Alignment.bottomRight,
    colors: [Color(0xFF065F46), Color(0xFF10B981), Color(0xFFC99A2E)],
  );

  /// User chat bubble — light emerald, slightly deeper than Linda's.
  static const LinearGradient userBubbleGradient = LinearGradient(
    begin: Alignment.topLeft,
    end: Alignment.bottomRight,
    colors: [Color(0xFFBFE8D2), Color(0xFF93D8B6)],
  );

  /// Linda chat bubble — the same emerald family, a shade lighter.
  static const LinearGradient agentBubbleGradient = LinearGradient(
    begin: Alignment.topLeft,
    end: Alignment.bottomRight,
    colors: [Color(0xFFF2FBF5), Color(0xFFDFF3E6)],
  );

  static const Color agentBubble = Color(0xF2F2FBF5);
  static const Color glass = Color(0xB8FFFDF5);
  static const Color glassStrong = Color(0xEDFFFDF5);

  // ---- Dark mode palette (deep emerald-black + gold) ----
  static const Color darkText = Color(0xFFECFDF5);
  static const Color darkMuted = Color(0xFFA7C4B5);
  static const Color darkAccent = Color(0xFF34D399);
  static const Color darkAgentBubble = Color(0xF50A2E22);
  static const Color darkGlass = Color(0xB806231A);
  static const Color darkGlassStrong = Color(0xE606231A);
  static const Color darkSheet = Color(0xF503130E);
  static const Color darkInputFill = Color(0xFF0A2E22);
  static const Color darkBorder = Color(0xFF8A6D1F);
  static const Color darkCard = Color(0xE60A2E22);

  static const LinearGradient darkUserBubbleGradient = LinearGradient(
    begin: Alignment.topLeft,
    end: Alignment.bottomRight,
    colors: [Color(0xFF166534), Color(0xFF14532D)],
  );

  static const LinearGradient darkAgentBubbleGradient = LinearGradient(
    begin: Alignment.topLeft,
    end: Alignment.bottomRight,
    colors: [Color(0xFF0A2E22), Color(0xFF06231A)],
  );

  /// Page background in dark mode: emerald-black -> deep emerald -> gold-black.
  static const LinearGradient darkBgGradient = LinearGradient(
    begin: Alignment.topLeft,
    end: Alignment.bottomRight,
    colors: [
      Color(0xFF03130E),
      Color(0xFF06231A),
      Color(0xFF0A2E22),
      Color(0xFF171407),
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

  static LinearGradient userBubbleGradientFor(BuildContext context) =>
      isDark(context) ? darkUserBubbleGradient : userBubbleGradient;

  static LinearGradient agentBubbleGradientFor(BuildContext context) =>
      isDark(context) ? darkAgentBubbleGradient : agentBubbleGradient;

  static Color sheetFor(BuildContext context) =>
      isDark(context) ? darkSheet : const Color(0xF5FFFDF5);

  static Color inputFillFor(BuildContext context) =>
      isDark(context) ? darkInputFill : const Color(0xFFFFFDF5);

  static Color borderFor(BuildContext context) =>
      isDark(context) ? darkBorder : const Color(0xFFD8C58A);

  static Color fieldBorderFor(BuildContext context) =>
      isDark(context) ? darkBorder : const Color(0xFFCFE3D4);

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
        secondary: goldSoft,
        surface: Color(0xFFFFFDF5),
        error: danger,
        onPrimary: Colors.white,
        onSurface: text,
      ),
      textTheme: const TextTheme(
        bodyMedium: TextStyle(color: text, fontSize: 15),
        bodySmall: TextStyle(color: muted, fontSize: 13),
        titleLarge: TextStyle(
          color: text,
          fontSize: 18,
          fontWeight: FontWeight.w700,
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
        fillColor: const Color(0xFFFFFDF5),
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(12),
          borderSide: const BorderSide(color: Color(0xFFCFE3D4)),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(12),
          borderSide: const BorderSide(color: Color(0xFFCFE3D4)),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(12),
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
        shadowColor: const Color(0x1F064E3B),
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(14),
          side: const BorderSide(color: Color(0xFFD8C58A), width: 0.75),
        ),
      ),
    );
  }

  static ThemeData dark() {
    return ThemeData(
      useMaterial3: true,
      brightness: Brightness.dark,
      scaffoldBackgroundColor: Colors.transparent,
      colorScheme: const ColorScheme.dark(
        primary: darkAccent,
        secondary: goldSoft,
        surface: darkCard,
        error: danger,
        onPrimary: Colors.white,
        onSurface: darkText,
      ),
      textTheme: const TextTheme(
        bodyMedium: TextStyle(color: darkText, fontSize: 15),
        bodySmall: TextStyle(color: darkMuted, fontSize: 13),
        titleLarge: TextStyle(
          color: darkText,
          fontSize: 18,
          fontWeight: FontWeight.w700,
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
          borderRadius: BorderRadius.circular(12),
          borderSide: const BorderSide(color: darkBorder),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(12),
          borderSide: const BorderSide(color: darkBorder),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(12),
          borderSide: const BorderSide(color: darkAccent, width: 1.5),
        ),
        contentPadding: const EdgeInsets.symmetric(
          horizontal: 12,
          vertical: 12,
        ),
      ),
      filledButtonTheme: FilledButtonThemeData(
        style: FilledButton.styleFrom(
          backgroundColor: darkAccent,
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
          borderRadius: BorderRadius.circular(14),
          side: const BorderSide(color: darkBorder, width: 0.75),
        ),
      ),
      dialogTheme: const DialogThemeData(backgroundColor: darkCard),
      bottomSheetTheme: const BottomSheetThemeData(
        backgroundColor: Colors.transparent,
      ),
      snackBarTheme: const SnackBarThemeData(
        backgroundColor: Color(0xFF0A2E22),
        contentTextStyle: TextStyle(color: darkText),
      ),
    );
  }
}

/// Full-screen emerald/ivory gradient + soft glows, matching the PWA.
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
                color: dark
                    ? const Color(0x2ED4AF37)
                    : const Color(0x47D4AF37),
                boxShadow: [
                  BoxShadow(
                    color: dark
                        ? const Color(0x2ED4AF37)
                        : const Color(0x47D4AF37),
                    blurRadius: 36,
                    spreadRadius: 12,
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
                color: dark
                    ? const Color(0x2E10B981)
                    : const Color(0x4210B981),
                boxShadow: [
                  BoxShadow(
                    color: dark
                        ? const Color(0x2E10B981)
                        : const Color(0x4210B981),
                    blurRadius: 36,
                    spreadRadius: 12,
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
                color: dark
                    ? const Color(0x24047857)
                    : const Color(0x2E047857),
                boxShadow: [
                  BoxShadow(
                    color: dark
                        ? const Color(0x24047857)
                        : const Color(0x2E047857),
                    blurRadius: 36,
                    spreadRadius: 12,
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
