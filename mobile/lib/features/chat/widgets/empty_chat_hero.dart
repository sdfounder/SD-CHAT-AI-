import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import '../../../core/theme/sd_chat_palette_extension.dart';
import '../../../core/theme/sd_chat_tokens.dart';
import '../../../shared/widgets/sd_card.dart';
import '../../../shared/widgets/sd_chat_logo_widget.dart';

class EmptyChatHero extends StatefulWidget {
  final ValueChanged<String> onSelectPrompt;

  const EmptyChatHero({super.key, required this.onSelectPrompt});

  @override
  State<EmptyChatHero> createState() => _EmptyChatHeroState();
}

class _EmptyChatHeroState extends State<EmptyChatHero> with SingleTickerProviderStateMixin {
  late AnimationController _pulseController;

  @override
  void initState() {
    super.initState();
    _pulseController = AnimationController(
      vsync: this,
      duration: const Duration(milliseconds: 2400),
    )..repeat(reverse: true);
  }

  @override
  void dispose() {
    _pulseController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final colors = context.sdColors;
    final reduceMotion = context.sdReduceMotion;

    final isMobile = MediaQuery.sizeOf(context).width < SDBreakpoints.tablet;
    final bottomPadding = isMobile
        ? MediaQuery.paddingOf(context).bottom + 104.0
        : SDSpacing.xl + 4;

    return Center(
      child: SingleChildScrollView(
        padding: EdgeInsets.fromLTRB(
          SDSpacing.xl,
          SDSpacing.xl + 4,
          SDSpacing.xl,
          bottomPadding,
        ),
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 640),
          child: Column(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              // Emblème Glowing Aura avec respiration discrète
              RepaintBoundary(
                child: AnimatedBuilder(
                  animation: _pulseController,
                  builder: (context, child) {
                    final pulseVal = reduceMotion ? 0.5 : _pulseController.value;
                    final glow = 0.12 + 0.14 * pulseVal;
                    return Container(
                      width: 68,
                      height: 68,
                      decoration: BoxDecoration(
                        color: colors.surfaceSecondary,
                        shape: BoxShape.circle,
                        border: Border.all(
                          color: colors.accent.withValues(alpha: 0.4 + 0.3 * pulseVal),
                          width: 1.4,
                        ),
                        boxShadow: [
                          BoxShadow(
                            color: colors.accent.withValues(alpha: glow),
                            blurRadius: 28,
                            spreadRadius: 3,
                          ),
                        ],
                      ),
                      child: child,
                    );
                  },
                  child: const Center(
                    child: SDChatLogo(
                      size: 40,
                      withGlow: false,
                    ),
                  ),
                ),
              ),
              const SizedBox(height: SDSpacing.xl - 2),

              // Titre & Sous-titre
              Text(
                'Que souhaitez-vous explorer ?',
                textAlign: TextAlign.center,
                style: TextStyle(
                  fontSize: 22,
                  fontWeight: FontWeight.w700,
                  color: colors.textPrimary,
                  letterSpacing: -0.4,
                ),
              ),
              const SizedBox(height: SDSpacing.sm),
              Text(
                'SD CHAT AI analyse, résume, rédige et conçoit avec vous en haute précision.',
                textAlign: TextAlign.center,
                style: TextStyle(
                  fontSize: 14,
                  color: colors.textSecondary,
                  height: 1.45,
                ),
              ),
              const SizedBox(height: SDSpacing.xl + 4),

              // Suggestions de prompts structurées
              _buildPromptCard(
                context,
                category: 'RAISONNEMENT',
                icon: Icons.lightbulb_outline_rounded,
                title: 'Explique un concept complexe',
                subtitle: 'Comprendre l\'informatique quantique simplement',
                prompt: 'Peux-tu m\'expliquer les principes de l\'informatique quantique de manière simple et intuitive ?',
              ),
              const SizedBox(height: SDSpacing.md - 2),
              _buildPromptCard(
                context,
                category: 'CODE & ARCHITECTURE',
                icon: Icons.code_rounded,
                title: 'Architecture backend & API',
                subtitle: 'Concevoir une architecture FastAPI propre et scalable',
                prompt: 'Propose-moi une architecture propre et modulaire pour une API FastAPI en Python.',
              ),
              const SizedBox(height: SDSpacing.md - 2),
              _buildPromptCard(
                context,
                category: 'RÉDACTION & SYNTHÈSE',
                icon: Icons.auto_stories_rounded,
                title: 'Synthèse exécutive',
                subtitle: 'Rédiger une synthèse de projet technologique',
                prompt: 'Rédige une synthèse exécutive structurée pour un projet d\'intelligence artificielle.',
              ),
              const SizedBox(height: SDSpacing.md - 2),
              _buildPromptCard(
                context,
                category: 'STRATÉGIE & INNOVATION',
                icon: Icons.rocket_launch_rounded,
                title: 'Plan d\'action technologique',
                subtitle: 'Feuille de route pour déployer une solution IA',
                prompt: 'Établis une feuille de route par étapes pour déployer une solution IA sécurisée en entreprise.',
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _buildPromptCard(
    BuildContext context, {
    required String category,
    required IconData icon,
    required String title,
    required String subtitle,
    required String prompt,
  }) {
    final colors = context.sdColors;

    return SDCard(
      padding: const EdgeInsets.symmetric(horizontal: SDSpacing.lg, vertical: SDSpacing.md + 1),
      borderRadius: SDRadius.lg,
      semanticLabel: '$category : $title. $subtitle',
      onTap: () {
        HapticFeedback.selectionClick();
        widget.onSelectPrompt(prompt);
      },
      child: Row(
        children: [
          Container(
            padding: const EdgeInsets.all(9),
            decoration: BoxDecoration(
              color: colors.surfaceHighlight,
              borderRadius: BorderRadius.circular(SDRadius.md),
              border: Border.all(color: colors.borderMedium, width: 0.6),
            ),
            child: Icon(icon, size: 20, color: colors.accent),
          ),
          const SizedBox(width: SDSpacing.md + 2),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  category,
                  style: TextStyle(
                    fontSize: 10,
                    fontWeight: FontWeight.w700,
                    color: colors.accent,
                    letterSpacing: 0.6,
                  ),
                ),
                const SizedBox(height: 2),
                Text(
                  title,
                  style: TextStyle(
                    fontSize: 14.5,
                    fontWeight: FontWeight.w600,
                    color: colors.textPrimary,
                  ),
                ),
                const SizedBox(height: 2),
                Text(
                  subtitle,
                  style: TextStyle(
                    fontSize: 12,
                    color: colors.textMuted,
                  ),
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                ),
              ],
            ),
          ),
          Icon(
            Icons.arrow_forward_ios_rounded,
            size: 13,
            color: colors.textMuted,
          ),
        ],
      ),
    );
  }
}
