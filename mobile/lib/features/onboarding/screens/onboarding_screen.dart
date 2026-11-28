import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import '../../../core/services/onboarding_service.dart';
import '../../../core/theme/sd_chat_palette_extension.dart';
import '../../../core/theme/sd_chat_tokens.dart';
import '../../../shared/widgets/sd_button.dart';
import '../widgets/onboarding_illustration.dart';
import '../widgets/onboarding_particles_painter.dart';
import '../widgets/onboarding_progress_indicator.dart';

class OnboardingItem {
  final String title;
  final String description;

  const OnboardingItem({
    required this.title,
    required this.description,
  });
}

class OnboardingScreen extends StatefulWidget {
  final VoidCallback? onCompleted;

  const OnboardingScreen({
    super.key,
    this.onCompleted,
  });

  @override
  State<OnboardingScreen> createState() => _OnboardingScreenState();
}

class _OnboardingScreenState extends State<OnboardingScreen>
    with SingleTickerProviderStateMixin {
  final PageController _pageController = PageController();
  late final AnimationController _ambientController;

  int _currentPage = 0;
  bool _isTransitioning = false;

  static const List<OnboardingItem> _pages = [
    OnboardingItem(
      title: 'Discutez avec SD CHAT AI',
      description:
          'Posez vos questions et obtenez des réponses intelligentes en quelques secondes.',
    ),
    OnboardingItem(
      title: 'Images et documents',
      description:
          'Ajoutez vos fichiers directement dans vos conversations.',
    ),
    OnboardingItem(
      title: 'Utilisez votre voix',
      description:
          'Dictez vos messages rapidement grâce à la reconnaissance vocale.',
    ),
    OnboardingItem(
      title: 'Vos conversations restent avec vous',
      description:
          'Retrouvez vos conversations synchronisées après avoir fermé l\'application.',
    ),
  ];

  @override
  void initState() {
    super.initState();
    _ambientController = AnimationController(
      vsync: this,
      duration: const Duration(seconds: 4),
    )..repeat();
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (context.sdReduceMotion) {
      if (_ambientController.isAnimating) {
        _ambientController.stop();
      }
    } else if (!_ambientController.isAnimating) {
      _ambientController.repeat();
    }
  }

  @override
  void dispose() {
    _ambientController.dispose();
    _pageController.dispose();
    super.dispose();
  }

  Future<void> _handleComplete() async {
    if (_isTransitioning) return;
    _isTransitioning = true;
    HapticFeedback.mediumImpact();

    await OnboardingService.instance.completeOnboarding();
    widget.onCompleted?.call();
  }

  void _handleNext() {
    if (_isTransitioning) return;
    HapticFeedback.lightImpact();

    if (_currentPage < _pages.length - 1) {
      if (context.sdReduceMotion) {
        _pageController.jumpToPage(_currentPage + 1);
      } else {
        _pageController.nextPage(
          duration: SDMotion.slow,
          curve: SDMotion.curve,
        );
      }
    } else {
      _handleComplete();
    }
  }

  @override
  Widget build(BuildContext context) {
    final colors = context.sdColors;
    final reduceMotion = context.sdReduceMotion;
    final bool isLastPage = _currentPage == _pages.length - 1;

    return Scaffold(
      backgroundColor: colors.background,
      body: Stack(
        children: [
          // 1. Fond particules et halo ambiant
          Positioned.fill(
            child: RepaintBoundary(
              child: AnimatedBuilder(
                animation: _ambientController,
                builder: (context, _) {
                  return CustomPaint(
                    painter: OnboardingParticlesPainter(
                      animationValue: reduceMotion ? 0.0 : _ambientController.value,
                      accentColor: colors.accent,
                      secondaryColor: colors.textSecondary,
                    ),
                  );
                },
              ),
            ),
          ),

          // 2. Contenu principal centré et responsive
          SafeArea(
            child: Center(
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 560),
                child: Column(
                  children: [
                    // Barre supérieure avec badge souverain + bouton « Passer »
                    Padding(
                      padding: const EdgeInsets.symmetric(
                        horizontal: SDSpacing.lg,
                        vertical: SDSpacing.sm,
                      ),
                      child: Row(
                        mainAxisAlignment: MainAxisAlignment.spaceBetween,
                        children: [
                          Container(
                            padding: const EdgeInsets.symmetric(
                              horizontal: SDSpacing.md - 2,
                              vertical: SDSpacing.xs,
                            ),
                            decoration: BoxDecoration(
                              color: colors.surfaceSecondary,
                              borderRadius: BorderRadius.circular(SDRadius.md),
                              border: Border.all(
                                color: colors.border,
                                width: 0.8,
                              ),
                            ),
                            child: Row(
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                Container(
                                  width: 6,
                                  height: 6,
                                  decoration: BoxDecoration(
                                    color: colors.accent,
                                    shape: BoxShape.circle,
                                  ),
                                ),
                                const SizedBox(width: SDSpacing.sm - 2),
                                Text(
                                  'SD CHAT AI',
                                  style: TextStyle(
                                    color: colors.textSecondary,
                                    fontSize: 11,
                                    fontWeight: FontWeight.w700,
                                    letterSpacing: 0.5,
                                  ),
                                ),
                              ],
                            ),
                          ),
                          Semantics(
                            button: true,
                            label: 'Passer l\'introduction',
                            child: TextButton(
                              onPressed: _handleComplete,
                              style: TextButton.styleFrom(
                                foregroundColor: colors.textSecondary,
                                padding: const EdgeInsets.symmetric(
                                  horizontal: SDSpacing.md,
                                  vertical: SDSpacing.xs + 2,
                                ),
                                minimumSize: const Size(48, 44),
                              ),
                              child: const Text(
                                'Passer',
                                style: TextStyle(
                                  fontSize: 13.5,
                                  fontWeight: FontWeight.w600,
                                  letterSpacing: 0.2,
                                ),
                              ),
                            ),
                          ),
                        ],
                      ),
                    ),

                    // Carousel PageView des 4 écrans
                    Expanded(
                      child: PageView.builder(
                        controller: _pageController,
                        onPageChanged: (index) {
                          setState(() {
                            _currentPage = index;
                          });
                        },
                        itemCount: _pages.length,
                        itemBuilder: (context, index) {
                          final item = _pages[index];

                          return AnimatedBuilder(
                            animation: _ambientController,
                            builder: (context, _) {
                              return Padding(
                                padding: const EdgeInsets.symmetric(horizontal: SDSpacing.xl + 4),
                                child: Column(
                                  mainAxisAlignment: MainAxisAlignment.center,
                                  children: [
                                    const Spacer(flex: 1),
                                    Flexible(
                                      flex: 6,
                                      child: FittedBox(
                                        fit: BoxFit.scaleDown,
                                        child: OnboardingIllustration(
                                          pageIndex: index,
                                          animationValue:
                                              reduceMotion ? 0.0 : _ambientController.value,
                                        ),
                                      ),
                                    ),
                                    const Spacer(flex: 1),
                                    Text(
                                      item.title,
                                      style: TextStyle(
                                        color: colors.textPrimary,
                                        fontSize: 24,
                                        fontWeight: FontWeight.w800,
                                        letterSpacing: -0.4,
                                        height: 1.25,
                                      ),
                                      textAlign: TextAlign.center,
                                    ),
                                    const SizedBox(height: SDSpacing.md + 2),
                                    Padding(
                                      padding: const EdgeInsets.symmetric(horizontal: SDSpacing.sm),
                                      child: Text(
                                        item.description,
                                        style: TextStyle(
                                          color: colors.textSecondary,
                                          fontSize: 14.5,
                                          fontWeight: FontWeight.w400,
                                          height: 1.45,
                                          letterSpacing: 0.1,
                                        ),
                                        textAlign: TextAlign.center,
                                      ),
                                    ),
                                    const Spacer(flex: 2),
                                  ],
                                ),
                              );
                            },
                          );
                        },
                      ),
                    ),

                    // Section Navigation inférieure : Indicateurs + Bouton SDButton
                    Padding(
                      padding: const EdgeInsets.fromLTRB(
                        SDSpacing.xl + 4,
                        0,
                        SDSpacing.xl + 4,
                        SDSpacing.xl,
                      ),
                      child: Column(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          OnboardingProgressIndicator(
                            count: _pages.length,
                            currentIndex: _currentPage,
                          ),
                          const SizedBox(height: SDSpacing.xl),
                          SDButton(
                            label: isLastPage
                                ? 'Commencer avec SD CHAT AI'
                                : 'Suivant',
                            icon: isLastPage
                                ? Icons.arrow_forward_rounded
                                : Icons.chevron_right_rounded,
                            size: SDButtonSize.lg,
                            fullWidth: true,
                            onPressed: _handleNext,
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}
