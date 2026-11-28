import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import '../../../core/theme/sd_chat_palette_extension.dart';
import '../../../core/theme/sd_chat_tokens.dart';
import '../../../shared/models/user_quota.dart';
import '../../../shared/widgets/sd_button.dart';
import '../../../shared/widgets/sd_card.dart';
import '../../premium/screens/premium_screen.dart';

class QuotaDialog extends StatelessWidget {
  final UserQuota quota;
  final VoidCallback? onRefresh;

  const QuotaDialog({
    super.key,
    required this.quota,
    this.onRefresh,
  });

  static Future<void> show(BuildContext context, UserQuota quota, {VoidCallback? onRefresh}) {
    return showDialog(
      context: context,
      builder: (ctx) => QuotaDialog(quota: quota, onRefresh: onRefresh),
    );
  }

  @override
  Widget build(BuildContext context) {
    final colors = context.sdColors;
    final bool isPremium = quota.isPremium;

    return Dialog(
      backgroundColor: colors.surface,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(SDRadius.xl - 2),
        side: BorderSide(
          color: isPremium ? colors.accent.withValues(alpha: 0.6) : colors.border,
          width: 1.2,
        ),
      ),
      child: SingleChildScrollView(
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: SDSpacing.xl - 2, vertical: SDSpacing.xl),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              // Header Plan
              Row(
                children: [
                  Container(
                    padding: const EdgeInsets.all(10),
                    decoration: BoxDecoration(
                      color: isPremium ? colors.accentDim : colors.surfaceHighlight,
                      shape: BoxShape.circle,
                    ),
                    child: Icon(
                      isPremium ? Icons.workspace_premium_rounded : Icons.bolt_rounded,
                      color: isPremium ? colors.accent : colors.textSecondary,
                      size: 24,
                    ),
                  ),
                  const SizedBox(width: SDSpacing.md + 2),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          isPremium ? 'Plan Premium Actif' : 'Plan Gratuit (Free)',
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                            color: colors.textPrimary,
                            fontSize: 17,
                            fontWeight: FontWeight.bold,
                          ),
                        ),
                        const SizedBox(height: 2),
                        Text(
                          isPremium
                              ? 'Accès étendu & prioritaire'
                              : 'Quotas journaliers standards',
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                            color: colors.textMuted,
                            fontSize: 12,
                          ),
                        ),
                      ],
                    ),
                  ),
                ],
              ),
              const SizedBox(height: SDSpacing.xl - 4),

              // Barre d'utilisation Messages
              _buildUsageSection(
                context,
                title: 'Messages Gemini',
                icon: Icons.chat_bubble_outline_rounded,
                used: quota.messagesUsed,
                limit: quota.messagesLimit,
                remaining: quota.messagesRemaining,
                accentColor: quota.isQuotaExceeded ? colors.error : colors.accent,
              ),
              const SizedBox(height: SDSpacing.md + 2),

              // Barre d'utilisation Pièces Jointes
              _buildUsageSection(
                context,
                title: 'Pièces jointes (Images & TXT)',
                icon: Icons.attach_file_rounded,
                used: quota.attachmentsUsed,
                limit: quota.attachmentsLimit,
                remaining: quota.attachmentsRemaining,
                accentColor: colors.textSecondary,
              ),
              const SizedBox(height: SDSpacing.lg),

              // Temps de réinitialisation
              Container(
                padding: const EdgeInsets.symmetric(horizontal: SDSpacing.md, vertical: SDSpacing.sm),
                decoration: BoxDecoration(
                  color: colors.canvas,
                  borderRadius: BorderRadius.circular(SDRadius.md - 2),
                  border: Border.all(color: colors.border, width: 0.8),
                ),
                child: Row(
                  children: [
                    Icon(Icons.schedule_rounded, size: 15, color: colors.textMuted),
                    const SizedBox(width: SDSpacing.sm),
                    Expanded(
                      child: Text(
                        '${quota.resetCountdownFormatted} (minuit UTC)',
                        style: TextStyle(color: colors.textMuted, fontSize: 12),
                      ),
                    ),
                  ],
                ),
              ),
              const SizedBox(height: SDSpacing.xl - 4),

              // Si Free : Encart incitation Premium
              if (!isPremium) ...[
                SDCard(
                  variant: SDCardVariant.accent,
                  padding: const EdgeInsets.all(SDSpacing.md),
                  borderRadius: SDRadius.md,
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Row(
                        children: [
                          Icon(Icons.star_rounded, color: colors.accent, size: 16),
                          const SizedBox(width: 6),
                          Expanded(
                            child: Text(
                              'Passez à SD CHAT AI Premium',
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: TextStyle(
                                color: colors.accent,
                                fontSize: 13,
                                fontWeight: FontWeight.w600,
                              ),
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 6),
                      Text(
                        '• 500 requêtes Gemini par jour\n• Jusqu\'à 50 pièces jointes par jour\n• Génération haute priorité sans attente',
                        style: TextStyle(
                          color: colors.textSecondary,
                          fontSize: 12,
                          height: 1.4,
                        ),
                      ),
                    ],
                  ),
                ),
                const SizedBox(height: SDSpacing.xl - 4),
              ],

              // Actions
              Row(
                children: [
                  Expanded(
                    child: SDButton(
                      label: 'Fermer',
                      variant: SDButtonVariant.secondary,
                      fullWidth: true,
                      onPressed: () {
                        HapticFeedback.selectionClick();
                        Navigator.of(context).pop();
                      },
                    ),
                  ),
                  if (!isPremium) ...[
                    const SizedBox(width: SDSpacing.md - 2),
                    Expanded(
                      child: SDButton(
                        label: 'Passer Premium',
                        variant: SDButtonVariant.primary,
                        fullWidth: true,
                        onPressed: () {
                          HapticFeedback.lightImpact();
                          Navigator.of(context).pop();
                          Navigator.of(context).push(
                            MaterialPageRoute(
                              builder: (_) => const PremiumScreen(),
                            ),
                          ).then((_) => onRefresh?.call());
                        },
                      ),
                    ),
                  ],
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _buildUsageSection(
    BuildContext context, {
    required String title,
    required IconData icon,
    required int used,
    required int limit,
    required int remaining,
    required Color accentColor,
  }) {
    final colors = context.sdColors;
    final double ratio = limit > 0 ? (used / limit).clamp(0.0, 1.0) : 0.0;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          children: [
            Icon(icon, size: 15, color: colors.textSecondary),
            const SizedBox(width: 6),
            Expanded(
              child: Text(
                title,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(
                  color: colors.textPrimary,
                  fontSize: 13,
                  fontWeight: FontWeight.w500,
                ),
              ),
            ),
            const SizedBox(width: SDSpacing.sm),
            Text(
              '$used / $limit',
              style: TextStyle(
                color: used >= limit ? colors.error : colors.textSecondary,
                fontSize: 12,
                fontWeight: FontWeight.w600,
              ),
            ),
          ],
        ),
        const SizedBox(height: 6),
        ClipRRect(
          borderRadius: BorderRadius.circular(4),
          child: LinearProgressIndicator(
            value: ratio,
            minHeight: 6,
            backgroundColor: colors.surfaceHighlight,
            valueColor: AlwaysStoppedAnimation<Color>(accentColor),
          ),
        ),
        const SizedBox(height: SDSpacing.xs),
        Text(
          '$remaining restant${remaining > 1 ? 's' : ''}',
          style: TextStyle(
            color: remaining == 0 ? colors.error : colors.textMuted,
            fontSize: 11,
          ),
        ),
      ],
    );
  }
}
