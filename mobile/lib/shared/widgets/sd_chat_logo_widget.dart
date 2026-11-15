import 'package:flutter/material.dart';
import '../../core/theme/sd_chat_colors.dart';
import 'sd_loading_indicator.dart';

/// Widget officiel pour afficher le logo officiel de SD CHAT AI.
/// Conforme aux standards d'intégration premium (ChatGPT, Claude, Gemini).
class SDChatLogo extends StatelessWidget {
  /// Taille du logo (hauteur ou largeur carrée).
  final double size;

  /// Largeur personnalisée si différente de la hauteur.
  final double? width;

  /// Hauteur personnalisée si différente de la largeur.
  final double? height;

  /// Si true, ajoute un halo d'ambiance discret ambré (Aura Amber).
  final bool withGlow;

  /// Facteur d'opacité du glow.
  final double glowOpacity;

  /// Mode d'ajustement du logo.
  final BoxFit fit;

  const SDChatLogo({
    super.key,
    this.size = 40.0,
    this.width,
    this.height,
    this.withGlow = false,
    this.glowOpacity = 0.25,
    this.fit = BoxFit.contain,
  });

  @override
  Widget build(BuildContext context) {
    final effectiveW = width ?? size;
    final effectiveH = height ?? size;

    Widget image = Image.asset(
      'assets/branding/sd_chat_logo.png',
      width: effectiveW,
      height: effectiveH,
      fit: fit,
      filterQuality: FilterQuality.high,
      isAntiAlias: true,
      errorBuilder: (context, error, stackTrace) {
        // Fallback discret en cas d'erreur de chargement
        return Icon(
          Icons.auto_awesome,
          size: size * 0.7,
          color: SDChatColors.primary,
        );
      },
    );

    if (!withGlow) {
      return SizedBox(
        width: effectiveW,
        height: effectiveH,
        child: Center(child: image),
      );
    }

    return Container(
      width: effectiveW,
      height: effectiveH,
      decoration: BoxDecoration(
        shape: BoxShape.circle,
        boxShadow: [
          BoxShadow(
            color: SDChatColors.primary.withValues(alpha: glowOpacity),
            blurRadius: effectiveW * 0.45,
            spreadRadius: effectiveW * 0.05,
          ),
        ],
      ),
      child: Center(child: image),
    );
  }
}

/// Logo animé pour écran de démarrage (Splash) ou d'attente (Loading).
/// Offre une apparition soignée (fade-in + micro scale) et une lueur subtile.
class SDChatAnimatedLogo extends StatefulWidget {
  final double size;
  final bool pulse;

  const SDChatAnimatedLogo({
    super.key,
    this.size = 72.0,
    this.pulse = true,
  });

  @override
  State<SDChatAnimatedLogo> createState() => _SDChatAnimatedLogoState();
}

class _SDChatAnimatedLogoState extends State<SDChatAnimatedLogo>
    with SingleTickerProviderStateMixin {
  late final AnimationController _controller;
  late final Animation<double> _scaleAnimation;
  late final Animation<double> _fadeAnimation;

  @override
  void initState() {
    super.initState();
    _controller = AnimationController(
      vsync: this,
      duration: const Duration(milliseconds: 1800),
    );

    _fadeAnimation = CurvedAnimation(
      parent: _controller,
      curve: const Interval(0.0, 0.65, curve: Curves.easeOutCubic),
    );

    _scaleAnimation = Tween<double>(begin: 0.92, end: 1.0).animate(
      CurvedAnimation(
        parent: _controller,
        curve: const Interval(0.0, 0.7, curve: Curves.easeOutCubic),
      ),
    );

    _controller.forward();

    if (widget.pulse) {
      _controller.addStatusListener((status) {
        if (status == AnimationStatus.completed) {
          _controller.repeat(reverse: true);
        }
      });
    }
  }

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: _controller,
      builder: (context, child) {
        final glowFactor = widget.pulse
            ? 0.18 + (0.15 * _controller.value)
            : 0.25;

        return FadeTransition(
          opacity: _fadeAnimation,
          child: ScaleTransition(
            scale: _scaleAnimation,
            child: SDChatLogo(
              size: widget.size,
              withGlow: true,
              glowOpacity: glowFactor,
            ),
          ),
        );
      },
    );
  }
}

/// Écran Splash / Démarrage officiel SD CHAT AI avec identité visuelle complète.
class SDChatSplashScreen extends StatelessWidget {
  final String? statusMessage;

  const SDChatSplashScreen({
    super.key,
    this.statusMessage,
  });

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: SDChatColors.background,
      body: SafeArea(
        child: Center(
          child: Column(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              const Spacer(flex: 3),

              // Logo officiel animé
              const SDChatAnimatedLogo(
                size: 88,
                pulse: true,
              ),

              const SizedBox(height: 24),

              // Titre officiel
              const Text(
                'SD CHAT AI',
                style: TextStyle(
                  fontSize: 22,
                  fontWeight: FontWeight.w700,
                  letterSpacing: -0.4,
                  color: SDChatColors.textPrimary,
                ),
              ),

              const SizedBox(height: 8),

              // Slogan officiel de l'application
              const Text(
                'L\'intelligence conversationnelle avancée',
                style: TextStyle(
                  fontSize: 13,
                  color: SDChatColors.textSecondary,
                  letterSpacing: 0.1,
                ),
              ),

              const Spacer(flex: 2),

              // Indicateur subtil de chargement officiel universel
              const SizedBox(
                width: 22,
                height: 22,
                child: SdLoadingIndicator.mini(
                  size: 22,
                  strokeWidth: 2.2,
                ),
              ),

              if (statusMessage != null) ...[
                const SizedBox(height: 12),
                Text(
                  statusMessage!,
                  style: const TextStyle(
                    fontSize: 11.5,
                    color: SDChatColors.textMuted,
                  ),
                ),
              ],

              const Spacer(flex: 1),

              // Signature officielle écosystème SD
              const Padding(
                padding: EdgeInsets.only(bottom: 16.0),
                child: Text(
                  'SD — Build the Future with AI • Sekou Diaby',
                  style: TextStyle(
                    fontSize: 11,
                    fontWeight: FontWeight.w500,
                    color: SDChatColors.textDisabled,
                    letterSpacing: 0.3,
                  ),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
