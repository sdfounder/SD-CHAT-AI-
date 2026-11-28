import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:intl/intl.dart';
import '../../../core/services/billing_service.dart';
import '../../../core/services/chat_api_service.dart';
import '../../../core/theme/sd_chat_palette_extension.dart';
import '../../../core/theme/sd_chat_tokens.dart';
import '../../../shared/models/user_quota.dart';
import '../../../shared/widgets/sd_button.dart';
import '../../../shared/widgets/sd_card.dart';
import '../../../shared/widgets/sd_sheet_header.dart';

class SDPlanItem {
  final String id;
  final String title;
  final String priceGNF;
  final String period;
  final String dailyRequests;
  final String modelAccess;
  final String memory;
  final String fallback;
  final String? badge;
  final List<String> features;

  const SDPlanItem({
    required this.id,
    required this.title,
    required this.priceGNF,
    required this.period,
    required this.dailyRequests,
    required this.modelAccess,
    required this.memory,
    required this.fallback,
    this.badge,
    required this.features,
  });

  Color resolveAccent(SDChatPaletteExtension colors, bool isDark) {
    return switch (id) {
      'free' => colors.textSecondary,
      'premium' => colors.accent,
      'vip' => isDark ? const Color(0xFF38BDF8) : const Color(0xFF0284C7),
      'black' => isDark ? const Color(0xFFF5C058) : const Color(0xFFB45309),
      _ => colors.accent,
    };
  }
}

const List<SDPlanItem> _kSDPlans = [
  SDPlanItem(
    id: 'free',
    title: 'SD FREE',
    priceGNF: '0 GNF',
    period: 'Gratuit',
    dailyRequests: '5 requêtes / jour',
    modelAccess: 'Modèle économique Gemini',
    memory: 'Contexte standard',
    fallback: 'Routage SD AI Gateway auto',
    features: [
      '5 requêtes IA par jour',
      'Modèle économique Google Gemini',
      'Routage automatique sécurisé',
      '3 pièces jointes par jour',
      'Mode hors ligne & historique local',
    ],
  ),
  SDPlanItem(
    id: 'premium',
    title: 'SD PREMIUM',
    priceGNF: '10 000 GNF',
    period: '/ mois',
    dailyRequests: '10 requêtes / jour',
    modelAccess: 'Modèles autorisés optimisés',
    memory: 'Mémoire conversationnelle active',
    fallback: 'Routage Gateway intelligent',
    badge: 'ACCESSIBLE',
    features: [
      '10 requêtes IA par jour',
      'Modèles autorisés & optimisés',
      'Mémoire conversationnelle continue',
      '50 pièces jointes par jour',
      'Dictée vocale et streaming continu',
      'Routage intelligent SD AI Gateway',
    ],
  ),
  SDPlanItem(
    id: 'vip',
    title: 'SD VIP',
    priceGNF: '50 000 GNF',
    period: '/ mois',
    dailyRequests: '25 requêtes / jour',
    modelAccess: 'Sélection manuelle débloquée',
    memory: 'Mémoire avancée longue durée',
    fallback: 'Bascule automatique de secours',
    badge: 'POPULAIRE',
    features: [
      '25 requêtes IA par jour',
      'Sélection manuelle du modèle IA activée',
      'Accès aux modèles VIP (Claude, GPT, Gemini Pro)',
      'Mémoire avancée longue durée',
      '100 pièces jointes par jour',
      'Bascule automatique de secours garantie',
    ],
  ),
  SDPlanItem(
    id: 'black',
    title: 'SD BLACK PREMIUM ULTRA',
    priceGNF: '250 000 GNF',
    period: '/ mois',
    dailyRequests: 'Haute capacité (Fair Use)',
    modelAccess: 'Modèles phares (Flagship)',
    memory: 'Priorité SD absolue & illimitée',
    fallback: 'Multi-fournisseur renforcé',
    badge: 'PRESTIGE ULTRA',
    features: [
      'Haute capacité avec Fair Use garanti',
      'Accès complet aux modèles phares (Flagships)',
      'Sélection manuelle libre de tous les modèles',
      'Priorité SD absolue d\'inférence',
      'Fallback multi-fournisseur renforcé sans coupure',
      'Pièces jointes haute capacité (500/j)',
      'Support VIP dédié et accès anticipé',
    ],
  ),
];

class PremiumScreen extends StatefulWidget {
  const PremiumScreen({super.key});

  @override
  State<PremiumScreen> createState() => _PremiumScreenState();
}

class _PremiumScreenState extends State<PremiumScreen> {
  final BillingService _billingService = BillingService();
  final ChatApiService _chatApi = ChatApiService();

  bool _isLoading = true;
  bool _isActionLoading = false;
  SubscriptionDetails? _subscription;
  UserQuota? _quota;
  String? _errorMessage;
  int _selectedPlanIndex = 1; // Default select SD PREMIUM

  @override
  void initState() {
    super.initState();
    _loadData();
  }

  Future<void> _loadData() async {
    setState(() {
      _isLoading = true;
      _errorMessage = null;
    });

    try {
      final sub = await _billingService.fetchSubscriptionDetails();
      final q = await _chatApi.fetchUserQuota();

      if (mounted) {
        setState(() {
          _subscription = sub;
          _quota = q;
          _isLoading = false;

          final currentPlan = (q?.plan ?? sub?.planId ?? 'free').toLowerCase();
          final idx = _kSDPlans.indexWhere((p) => p.id == currentPlan);
          if (idx != -1) {
            _selectedPlanIndex = idx;
          }
        });
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          _errorMessage = 'Impossible de charger vos informations d\'abonnement.';
          _isLoading = false;
        });
      }
    }
  }

  Future<void> _handleStripeCheckout(SDPlanItem plan) async {
    final colors = context.sdColors;
    HapticFeedback.lightImpact();
    setState(() => _isActionLoading = true);
    try {
      final checkoutUrl = await _billingService.createCheckoutSession(
        successUrl: 'https://sd-chat.ai/billing/success',
        cancelUrl: 'https://sd-chat.ai/billing/cancel',
      );

      if (checkoutUrl != null) {
        final opened = await _billingService.launchExternalUrl(checkoutUrl);
        if (!opened && mounted) {
          ScaffoldMessenger.of(context).showSnackBar(
            SnackBar(
              backgroundColor: colors.surface,
              content: Text(
                'Impossible d\'ouvrir la page Stripe Checkout.',
                style: TextStyle(color: colors.textPrimary),
              ),
            ),
          );
        }
      } else if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            backgroundColor: colors.surface,
            content: Text(
              'Erreur lors de la génération de la session de paiement.',
              style: TextStyle(color: colors.textPrimary),
            ),
          ),
        );
      }
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            backgroundColor: colors.surface,
            content: Text(
              'Erreur: $e',
              style: TextStyle(color: colors.textPrimary),
            ),
          ),
        );
      }
    } finally {
      if (mounted) setState(() => _isActionLoading = false);
    }
  }

  void _showMobileMoneyModal(SDPlanItem plan) {
    final colors = context.sdColors;
    HapticFeedback.lightImpact();
    showModalBottomSheet(
      context: context,
      backgroundColor: colors.surface,
      isScrollControlled: true,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(SDRadius.xl)),
      ),
      builder: (ctx) {
        return Padding(
          padding: EdgeInsets.only(
            left: SDSpacing.xl,
            right: SDSpacing.xl,
            top: SDSpacing.md,
            bottom: MediaQuery.of(ctx).viewInsets.bottom + SDSpacing.xxl,
          ),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              const SDSheetHeader(
                title: 'Mobile Money Guinée (GNF)',
                subtitle: 'Orange Money • MTN MoMo Guinée (+224)',
                icon: Icons.phone_android_rounded,
              ),
              const SizedBox(height: SDSpacing.lg),
              SDCard(
                variant: SDCardVariant.elevated,
                padding: const EdgeInsets.all(SDSpacing.lg),
                borderRadius: SDRadius.md,
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        Text('Formule :',
                            style: TextStyle(color: colors.textMuted, fontSize: 13)),
                        Flexible(
                          child: Text(
                            plan.title,
                            overflow: TextOverflow.ellipsis,
                            style: TextStyle(
                              color: colors.textPrimary,
                              fontWeight: FontWeight.bold,
                              fontSize: 13,
                            ),
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: SDSpacing.sm),
                    Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        Text('Montant officiel :',
                            style: TextStyle(color: colors.textMuted, fontSize: 13)),
                        Text(
                          '${plan.priceGNF} ${plan.period}',
                          style: TextStyle(
                            color: colors.accent,
                            fontWeight: FontWeight.bold,
                            fontSize: 14,
                          ),
                        ),
                      ],
                    ),
                  ],
                ),
              ),
              const SizedBox(height: SDSpacing.lg),
              Container(
                padding: const EdgeInsets.all(SDSpacing.md + 2),
                decoration: BoxDecoration(
                  color: colors.warning.withValues(alpha: 0.1),
                  borderRadius: BorderRadius.circular(SDRadius.md),
                  border: Border.all(color: colors.warning.withValues(alpha: 0.3)),
                ),
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Icon(Icons.info_outline_rounded, color: colors.warning, size: 20),
                    const SizedBox(width: SDSpacing.sm + 2),
                    Expanded(
                      child: Text(
                        'Les passerelles Orange Money et MTN MoMo Guinée sont en phase finale d\'homologation marchande avec les opérateurs télécoms de Conakry. Le paiement international sécurisé par carte Stripe est disponible immédiatement.',
                        style: TextStyle(
                          color: colors.textSecondary,
                          fontSize: 12.5,
                          height: 1.4,
                        ),
                      ),
                    ),
                  ],
                ),
              ),
              const SizedBox(height: SDSpacing.xl),
              SDButton(
                label: 'Payer par Carte Bancaire (Stripe)',
                icon: Icons.credit_card_rounded,
                size: SDButtonSize.lg,
                fullWidth: true,
                onPressed: () {
                  Navigator.pop(ctx);
                  _handleStripeCheckout(plan);
                },
              ),
            ],
          ),
        );
      },
    );
  }

  void _showPaymentPicker(SDPlanItem plan) {
    final colors = context.sdColors;
    HapticFeedback.lightImpact();
    showModalBottomSheet(
      context: context,
      backgroundColor: colors.surface,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(SDRadius.xl)),
      ),
      builder: (ctx) {
        return SafeArea(
          child: Padding(
            padding: const EdgeInsets.fromLTRB(
              SDSpacing.xl,
              SDSpacing.md,
              SDSpacing.xl,
              SDSpacing.xl,
            ),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                SDSheetHeader(
                  title: 'Choisir le mode de paiement',
                  subtitle: '${plan.title} — ${plan.priceGNF} ${plan.period}',
                  icon: Icons.payments_outlined,
                ),
                const SizedBox(height: SDSpacing.lg),
                SDCard(
                  variant: SDCardVariant.elevated,
                  padding: const EdgeInsets.symmetric(
                    horizontal: SDSpacing.lg,
                    vertical: SDSpacing.md + 2,
                  ),
                  borderRadius: SDRadius.md,
                  semanticLabel: 'Payer par Carte Bancaire Internationale avec Stripe',
                  onTap: () {
                    Navigator.pop(ctx);
                    _handleStripeCheckout(plan);
                  },
                  child: Row(
                    children: [
                      Icon(Icons.credit_card_rounded, color: colors.accent, size: 26),
                      const SizedBox(width: SDSpacing.md + 2),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              'Carte Bancaire Internationale',
                              style: TextStyle(
                                color: colors.textPrimary,
                                fontWeight: FontWeight.bold,
                                fontSize: 14.5,
                              ),
                            ),
                            const SizedBox(height: 2),
                            Text(
                              'Stripe Checkout • Visa, Mastercard, Apple Pay',
                              style: TextStyle(color: colors.textMuted, fontSize: 12),
                            ),
                          ],
                        ),
                      ),
                      Icon(
                        Icons.arrow_forward_ios_rounded,
                        size: 16,
                        color: colors.textSecondary,
                      ),
                    ],
                  ),
                ),
                const SizedBox(height: SDSpacing.md),
                SDCard(
                  variant: SDCardVariant.elevated,
                  padding: const EdgeInsets.symmetric(
                    horizontal: SDSpacing.lg,
                    vertical: SDSpacing.md + 2,
                  ),
                  borderRadius: SDRadius.md,
                  semanticLabel: 'Informations Mobile Money Guinée en GNF',
                  onTap: () {
                    Navigator.pop(ctx);
                    _showMobileMoneyModal(plan);
                  },
                  child: Row(
                    children: [
                      const Icon(
                        Icons.phone_iphone_rounded,
                        color: Color(0xFFFF7900),
                        size: 26,
                      ),
                      const SizedBox(width: SDSpacing.md + 2),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              'Mobile Money Guinée (GNF)',
                              style: TextStyle(
                                color: colors.textPrimary,
                                fontWeight: FontWeight.bold,
                                fontSize: 14.5,
                              ),
                            ),
                            const SizedBox(height: 2),
                            Text(
                              'Orange Money • MTN MoMo (+224)',
                              style: TextStyle(color: colors.textMuted, fontSize: 12),
                            ),
                          ],
                        ),
                      ),
                      Icon(
                        Icons.arrow_forward_ios_rounded,
                        size: 16,
                        color: colors.textSecondary,
                      ),
                    ],
                  ),
                ),
              ],
            ),
          ),
        );
      },
    );
  }

  Future<void> _handlePortal() async {
    final colors = context.sdColors;
    HapticFeedback.lightImpact();
    setState(() => _isActionLoading = true);
    try {
      final portalUrl = await _billingService.createPortalSession(
        returnUrl: 'https://sd-chat.ai/billing/return',
      );

      if (portalUrl != null) {
        final opened = await _billingService.launchExternalUrl(portalUrl);
        if (!opened && mounted) {
          ScaffoldMessenger.of(context).showSnackBar(
            SnackBar(
              backgroundColor: colors.surface,
              content: Text(
                'Impossible d\'ouvrir le Portail Client Stripe.',
                style: TextStyle(color: colors.textPrimary),
              ),
            ),
          );
        }
      } else if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            backgroundColor: colors.surface,
            content: Text(
              'Erreur lors de la génération du portail client.',
              style: TextStyle(color: colors.textPrimary),
            ),
          ),
        );
      }
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            backgroundColor: colors.surface,
            content: Text(
              'Erreur: $e',
              style: TextStyle(color: colors.textPrimary),
            ),
          ),
        );
      }
    } finally {
      if (mounted) setState(() => _isActionLoading = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final colors = context.sdColors;
    final currentPlanId = (_quota?.plan ?? _subscription?.planId ?? 'free').toLowerCase();
    final isUserPaid = _quota?.isPaidPlan ?? _subscription?.isPremium ?? false;
    final selectedPlan = _kSDPlans[_selectedPlanIndex];
    final isCurrentSelected = (selectedPlan.id == currentPlanId);

    return Scaffold(
      backgroundColor: colors.background,
      appBar: AppBar(
        backgroundColor: colors.surface,
        elevation: 0,
        leading: IconButton(
          tooltip: 'Retour',
          icon: Icon(
            Icons.arrow_back_ios_new_rounded,
            size: 20,
            color: colors.textPrimary,
          ),
          onPressed: () => Navigator.of(context).pop(),
        ),
        title: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(Icons.workspace_premium_rounded, color: colors.accent, size: 22),
            const SizedBox(width: SDSpacing.sm),
            Flexible(
              child: Text(
                'SD CHAT AI Premium',
                overflow: TextOverflow.ellipsis,
                style: TextStyle(
                  color: colors.textPrimary,
                  fontSize: 17,
                  fontWeight: FontWeight.bold,
                ),
              ),
            ),
          ],
        ),
        centerTitle: true,
      ),
      body: _isLoading
          ? Center(child: CircularProgressIndicator(color: colors.accent))
          : RefreshIndicator(
              color: colors.accent,
              backgroundColor: colors.surface,
              onRefresh: _loadData,
              child: SingleChildScrollView(
                physics: const AlwaysScrollableScrollPhysics(),
                padding: const EdgeInsets.symmetric(
                  horizontal: SDSpacing.lg + 2,
                  vertical: SDSpacing.xl,
                ),
                child: Center(
                  child: ConstrainedBox(
                    constraints: const BoxConstraints(maxWidth: 820),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        if (_errorMessage != null)
                          Container(
                            padding: const EdgeInsets.all(SDSpacing.md),
                            margin: const EdgeInsets.only(bottom: SDSpacing.lg),
                            decoration: BoxDecoration(
                              color: colors.error.withValues(alpha: 0.14),
                              borderRadius: BorderRadius.circular(SDRadius.sm + 2),
                              border: Border.all(
                                color: colors.error.withValues(alpha: 0.35),
                              ),
                            ),
                            child: Text(
                              _errorMessage!,
                              style: TextStyle(color: colors.error, fontSize: 13),
                            ),
                          ),

                        // Carte d'état actuel de l'utilisateur
                        _buildCurrentStatusCard(colors, currentPlanId, isUserPaid),
                        const SizedBox(height: SDSpacing.xl),

                        // Sélecteur des 4 formules officielles SD
                        _buildPlansTabBar(colors),
                        const SizedBox(height: SDSpacing.lg),

                        // Carte détaillée de la formule sélectionnée
                        _buildSelectedPlanCard(colors, selectedPlan, isCurrentSelected),
                        const SizedBox(height: SDSpacing.xl),

                        // Bouton d'action principal
                        if (isCurrentSelected && isUserPaid) ...[
                          SDButton(
                            label: 'Gérer mon abonnement actif (Portail)',
                            icon: Icons.manage_accounts_rounded,
                            variant: SDButtonVariant.secondary,
                            size: SDButtonSize.lg,
                            fullWidth: true,
                            isLoading: _isActionLoading,
                            onPressed: _isActionLoading ? null : _handlePortal,
                          ),
                        ] else if (!isCurrentSelected && selectedPlan.id != 'free') ...[
                          _buildUpgradeButton(colors, selectedPlan),
                        ] else if (isCurrentSelected && selectedPlan.id == 'free') ...[
                          _buildDisabledCurrentButton(
                            colors,
                            'Vous utilisez actuellement SD FREE',
                          ),
                        ],

                        const SizedBox(height: SDSpacing.xxl),

                        // Comparatif synthétique des 4 offres
                        _buildComparisonMatrix(colors),
                        const SizedBox(height: SDSpacing.xxl),

                        // Garanties de sécurité & souveraineté
                        _buildSecurityBanner(colors),
                      ],
                    ),
                  ),
                ),
              ),
            ),
    );
  }

  Widget _buildCurrentStatusCard(
    SDChatPaletteExtension colors,
    String currentPlanId,
    bool isPaid,
  ) {
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final activeItem = _kSDPlans.firstWhere(
      (p) => p.id == currentPlanId,
      orElse: () => _kSDPlans[0],
    );
    final tierAccent = activeItem.resolveAccent(colors, isDark);

    return Container(
      padding: const EdgeInsets.all(SDSpacing.lg + 2),
      decoration: BoxDecoration(
        color: colors.surface,
        borderRadius: BorderRadius.circular(SDRadius.lg + 2),
        border: Border.all(
          color: isPaid ? tierAccent.withValues(alpha: 0.6) : colors.border,
          width: 1.2,
        ),
      ),
      child: Row(
        children: [
          Container(
            padding: const EdgeInsets.all(SDSpacing.md),
            decoration: BoxDecoration(
              color: tierAccent.withValues(alpha: 0.14),
              shape: BoxShape.circle,
            ),
            child: Icon(
              isPaid ? Icons.workspace_premium_rounded : Icons.bolt_rounded,
              color: tierAccent,
              size: 26,
            ),
          ),
          const SizedBox(width: SDSpacing.md + 2),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  isPaid ? 'Abonnement Actif' : 'Formule par Défaut',
                  style: TextStyle(
                    color: colors.textMuted,
                    fontSize: 11.5,
                    fontWeight: FontWeight.w500,
                  ),
                ),
                const SizedBox(height: 2),
                Text(
                  activeItem.title,
                  style: TextStyle(
                    color: colors.textPrimary,
                    fontSize: 16.5,
                    fontWeight: FontWeight.bold,
                  ),
                ),
                if (_subscription?.currentPeriodEnd != null && isPaid) ...[
                  const SizedBox(height: 3),
                  Text(
                    'Renouvellement : ${DateFormat('dd MMMM yyyy', 'fr_FR').format(_subscription!.currentPeriodEnd!)}',
                    style: TextStyle(color: colors.textSecondary, fontSize: 11.5),
                  ),
                ],
              ],
            ),
          ),
          const SizedBox(width: SDSpacing.sm),
          Container(
            padding: const EdgeInsets.symmetric(
              horizontal: SDSpacing.md - 2,
              vertical: 5,
            ),
            decoration: BoxDecoration(
              color: tierAccent.withValues(alpha: 0.14),
              borderRadius: BorderRadius.circular(SDRadius.md),
              border: Border.all(color: tierAccent.withValues(alpha: 0.4)),
            ),
            child: Text(
              activeItem.priceGNF,
              style: TextStyle(
                color: tierAccent,
                fontSize: 11,
                fontWeight: FontWeight.bold,
              ),
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildPlansTabBar(SDChatPaletteExtension colors) {
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final reduceMotion = context.sdReduceMotion;

    return LayoutBuilder(
      builder: (context, constraints) {
        final isWide = constraints.maxWidth >= SDBreakpoints.tablet;
        final chips = List.generate(_kSDPlans.length, (index) {
          final plan = _kSDPlans[index];
          final isSelected = index == _selectedPlanIndex;
          final tierAccent = plan.resolveAccent(colors, isDark);

          final chip = Semantics(
            button: true,
            selected: isSelected,
            label: 'Sélectionner l\'offre ${plan.title} à ${plan.priceGNF}',
            child: InkWell(
              onTap: () {
                HapticFeedback.selectionClick();
                setState(() => _selectedPlanIndex = index);
              },
              borderRadius: BorderRadius.circular(SDRadius.md),
              child: AnimatedContainer(
                duration: reduceMotion ? Duration.zero : SDMotion.fast,
                curve: SDMotion.curve,
                constraints: const BoxConstraints(minHeight: 44),
                padding: const EdgeInsets.symmetric(
                  horizontal: SDSpacing.md + 2,
                  vertical: SDSpacing.sm + 2,
                ),
                decoration: BoxDecoration(
                  color: isSelected ? tierAccent.withValues(alpha: 0.16) : colors.surface,
                  borderRadius: BorderRadius.circular(SDRadius.md),
                  border: Border.all(
                    color: isSelected ? tierAccent : colors.border,
                    width: isSelected ? 1.4 : 1.0,
                  ),
                ),
                child: Row(
                  mainAxisSize: MainAxisSize.min,
                  mainAxisAlignment: MainAxisAlignment.center,
                  children: [
                    if (plan.badge != null && isSelected) ...[
                      Container(
                        width: 6,
                        height: 6,
                        margin: const EdgeInsets.only(right: 6),
                        decoration: BoxDecoration(color: tierAccent, shape: BoxShape.circle),
                      ),
                    ],
                    Flexible(
                      child: Text(
                        plan.title.replaceFirst('SD ', ''),
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(
                          color: isSelected ? tierAccent : colors.textSecondary,
                          fontSize: 12.5,
                          fontWeight: isSelected ? FontWeight.bold : FontWeight.w500,
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            ),
          );

          if (isWide) {
            return Expanded(
              child: Padding(
                padding: EdgeInsets.only(
                  right: index < _kSDPlans.length - 1 ? SDSpacing.sm : 0,
                ),
                child: chip,
              ),
            );
          }

          return Padding(
            padding: EdgeInsets.only(
              right: index < _kSDPlans.length - 1 ? SDSpacing.sm : 0,
            ),
            child: chip,
          );
        });

        if (isWide) {
          return Row(children: chips);
        }

        return SingleChildScrollView(
          scrollDirection: Axis.horizontal,
          physics: const BouncingScrollPhysics(),
          child: Row(children: chips),
        );
      },
    );
  }

  Widget _buildSelectedPlanCard(
    SDChatPaletteExtension colors,
    SDPlanItem plan,
    bool isCurrent,
  ) {
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final tierAccent = plan.resolveAccent(colors, isDark);

    return Container(
      padding: const EdgeInsets.all(SDSpacing.xl - 2),
      decoration: BoxDecoration(
        color: colors.surface,
        borderRadius: BorderRadius.circular(SDRadius.lg + 4),
        border: Border.all(color: tierAccent.withValues(alpha: 0.55), width: 1.3),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              Expanded(
                child: Text(
                  plan.title,
                  style: TextStyle(
                    color: colors.textPrimary,
                    fontSize: 18,
                    fontWeight: FontWeight.bold,
                  ),
                ),
              ),
              if (plan.badge != null) ...[
                const SizedBox(width: SDSpacing.sm),
                Container(
                  padding: const EdgeInsets.symmetric(
                    horizontal: SDSpacing.sm,
                    vertical: SDSpacing.xs,
                  ),
                  decoration: BoxDecoration(
                    color: tierAccent.withValues(alpha: 0.18),
                    borderRadius: BorderRadius.circular(SDRadius.sm),
                    border: Border.all(color: tierAccent.withValues(alpha: 0.4)),
                  ),
                  child: Text(
                    plan.badge!,
                    style: TextStyle(
                      color: tierAccent,
                      fontSize: 10,
                      fontWeight: FontWeight.bold,
                    ),
                  ),
                ),
              ],
            ],
          ),
          const SizedBox(height: SDSpacing.md + 2),
          Row(
            crossAxisAlignment: CrossAxisAlignment.baseline,
            textBaseline: TextBaseline.alphabetic,
            children: [
              Text(
                plan.priceGNF,
                style: TextStyle(
                  color: colors.textPrimary,
                  fontSize: 30,
                  fontWeight: FontWeight.bold,
                  letterSpacing: -0.5,
                ),
              ),
              const SizedBox(width: 6),
              Text(
                plan.period,
                style: TextStyle(
                  color: colors.textMuted,
                  fontSize: 14,
                ),
              ),
            ],
          ),
          const SizedBox(height: SDSpacing.lg + 2),
          Divider(color: colors.border, height: 1),
          const SizedBox(height: SDSpacing.lg),
          ...plan.features.map((f) => _buildFeatureRow(colors, f, tierAccent)),
        ],
      ),
    );
  }

  Widget _buildFeatureRow(
    SDChatPaletteExtension colors,
    String label,
    Color checkColor,
  ) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 5.5),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(Icons.check_circle_rounded, size: 18, color: checkColor),
          const SizedBox(width: SDSpacing.sm + 2),
          Expanded(
            child: Text(
              label,
              style: TextStyle(
                color: colors.textSecondary,
                fontSize: 13,
                height: 1.35,
              ),
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildUpgradeButton(SDChatPaletteExtension colors, SDPlanItem plan) {
    return SDButton(
      label: 'Passer à ${plan.title} (${plan.priceGNF})',
      icon: Icons.flash_on_rounded,
      size: SDButtonSize.lg,
      fullWidth: true,
      isLoading: _isActionLoading,
      onPressed: _isActionLoading ? null : () => _showPaymentPicker(plan),
    );
  }

  Widget _buildDisabledCurrentButton(
    SDChatPaletteExtension colors,
    String label,
  ) {
    return Container(
      constraints: const BoxConstraints(minHeight: 48),
      padding: const EdgeInsets.symmetric(
        vertical: SDSpacing.md + 2,
        horizontal: SDSpacing.lg,
      ),
      decoration: BoxDecoration(
        color: colors.surfaceHighlight,
        borderRadius: BorderRadius.circular(SDRadius.md),
        border: Border.all(color: colors.border),
      ),
      alignment: Alignment.center,
      child: Text(
        label,
        style: TextStyle(
          color: colors.textMuted,
          fontSize: 13.5,
          fontWeight: FontWeight.w600,
        ),
      ),
    );
  }

  Widget _buildComparisonMatrix(SDChatPaletteExtension colors) {
    return SDCard(
      padding: const EdgeInsets.all(SDSpacing.lg + 2),
      borderRadius: SDRadius.lg + 2,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            'Grille Officielle des 4 Plans SD',
            style: TextStyle(
              color: colors.textPrimary,
              fontSize: 15,
              fontWeight: FontWeight.bold,
            ),
          ),
          const SizedBox(height: SDSpacing.md + 2),
          _buildMatrixRow(colors, 'SD FREE', '0 GNF', '5 req/j', 'Modèle auto'),
          Divider(color: colors.border, height: SDSpacing.lg),
          _buildMatrixRow(
              colors, 'SD PREMIUM', '10 000 GNF', '10 req/j', 'Mémoire active'),
          Divider(color: colors.border, height: SDSpacing.lg),
          _buildMatrixRow(colors, 'SD VIP', '50 000 GNF', '25 req/j',
              'Choix du modèle débloqué'),
          Divider(color: colors.border, height: SDSpacing.lg),
          _buildMatrixRow(colors, 'SD BLACK ULTRA', '250 000 GNF', 'Fair Use Max',
              'Modèles Phares VIP'),
        ],
      ),
    );
  }

  Widget _buildMatrixRow(
    SDChatPaletteExtension colors,
    String plan,
    String price,
    String quota,
    String advantage,
  ) {
    return Row(
      children: [
        Expanded(
          flex: 4,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                plan,
                style: TextStyle(
                  color: colors.textPrimary,
                  fontSize: 13,
                  fontWeight: FontWeight.w700,
                ),
              ),
              Text(
                price,
                style: TextStyle(color: colors.accent, fontSize: 11.5),
              ),
            ],
          ),
        ),
        Expanded(
          flex: 3,
          child: Text(
            quota,
            style: TextStyle(color: colors.textSecondary, fontSize: 12),
          ),
        ),
        Expanded(
          flex: 4,
          child: Text(
            advantage,
            style: TextStyle(color: colors.textMuted, fontSize: 11.5),
            textAlign: TextAlign.right,
          ),
        ),
      ],
    );
  }

  Widget _buildSecurityBanner(SDChatPaletteExtension colors) {
    return Container(
      padding: const EdgeInsets.all(SDSpacing.md + 2),
      decoration: BoxDecoration(
        color: colors.surfaceSecondary,
        borderRadius: BorderRadius.circular(SDRadius.md),
        border: Border.all(color: colors.border),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(Icons.shield_outlined, size: 18, color: colors.textMuted),
          const SizedBox(width: SDSpacing.sm + 2),
          Expanded(
            child: Text(
              'Paiements sécurisés par Stripe et Mobile Money Guinée. Aucune donnée bancaire n\'est stockée par nos serveurs. Conforme aux normes SD de protection de la vie privée.',
              style: TextStyle(
                color: colors.textMuted,
                fontSize: 11.5,
                height: 1.4,
              ),
            ),
          ),
        ],
      ),
    );
  }
}
