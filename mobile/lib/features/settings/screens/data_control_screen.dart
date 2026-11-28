import 'package:flutter/material.dart';
import '../../../core/i18n/settings_strings.dart';
import '../../../core/services/settings_service.dart';
import '../../../core/theme/sd_chat_palette_extension.dart';
import '../../../core/theme/sd_chat_tokens.dart';
import '../../../shared/widgets/sd_button.dart';
import '../../../shared/widgets/sd_card.dart';
import '../../../shared/widgets/sd_text_field.dart';
import '../services/data_control_service.dart';
import 'shared_links_screen.dart';

class DataControlScreen extends StatefulWidget {
  const DataControlScreen({super.key});

  @override
  State<DataControlScreen> createState() => _DataControlScreenState();
}

class _DataControlScreenState extends State<DataControlScreen> {
  final _dataService = DataControlService.instance;
  int _cacheSizeBytes = 0;
  bool _isLoadingCache = true;
  bool _isProcessing = false;

  @override
  void initState() {
    super.initState();
    _refreshCacheSize();
  }

  Future<void> _refreshCacheSize() async {
    final size = await _dataService.getCacheSizeBytes();
    if (mounted) {
      setState(() {
        _cacheSizeBytes = size;
        _isLoadingCache = false;
      });
    }
  }

  Future<void> _clearCache() async {
    final colors = context.sdColors;
    setState(() => _isProcessing = true);
    final success = await _dataService.clearAppCache();
    await _refreshCacheSize();
    if (mounted) {
      setState(() => _isProcessing = false);
      final lang = SettingsService.instance.languageCode;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(success
              ? SettingsStrings.t('cache_cleared', lang)
              : 'Échec du vidage du cache.'),
          backgroundColor: success ? colors.success : colors.error,
        ),
      );
    }
  }

  Future<void> _clearLocalData() async {
    final colors = context.sdColors;
    final lang = SettingsService.instance.languageCode;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        backgroundColor: colors.surface,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(SDRadius.lg + 2),
          side: BorderSide(color: colors.borderMedium, width: 0.8),
        ),
        title: Text(
          SettingsStrings.t('clear_local_title', lang),
          style: TextStyle(color: colors.textPrimary, fontWeight: FontWeight.w700),
        ),
        content: Text(
          SettingsStrings.t('clear_local_confirm', lang),
          style: TextStyle(color: colors.textSecondary, height: 1.4),
        ),
        actions: [
          SDButton(
            label: SettingsStrings.t('cancel', lang),
            variant: SDButtonVariant.ghost,
            size: SDButtonSize.sm,
            onPressed: () => Navigator.pop(ctx, false),
          ),
          SDButton(
            label: SettingsStrings.t('confirm', lang),
            size: SDButtonSize.sm,
            onPressed: () => Navigator.pop(ctx, true),
          ),
        ],
      ),
    );

    if (confirmed == true) {
      setState(() => _isProcessing = true);
      final success = await _dataService.clearLocalData();
      if (mounted) {
        setState(() => _isProcessing = false);
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(success
                ? SettingsStrings.t('local_cleared_success', lang)
                : 'Erreur lors de la suppression.'),
            backgroundColor: success ? colors.success : colors.error,
          ),
        );
      }
    }
  }

  Future<void> _deleteCloudData() async {
    final colors = context.sdColors;
    final lang = SettingsService.instance.languageCode;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        backgroundColor: colors.surface,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(SDRadius.lg + 2),
          side: BorderSide(color: colors.borderMedium, width: 0.8),
        ),
        title: Text(
          SettingsStrings.t('delete_cloud_title', lang),
          style: TextStyle(color: colors.error, fontWeight: FontWeight.w700),
        ),
        content: Text(
          SettingsStrings.t('delete_cloud_confirm', lang),
          style: TextStyle(color: colors.textSecondary, height: 1.4),
        ),
        actions: [
          SDButton(
            label: SettingsStrings.t('cancel', lang),
            variant: SDButtonVariant.ghost,
            size: SDButtonSize.sm,
            onPressed: () => Navigator.pop(ctx, false),
          ),
          SDButton(
            label: SettingsStrings.t('delete_cloud_btn', lang),
            variant: SDButtonVariant.danger,
            size: SDButtonSize.sm,
            onPressed: () => Navigator.pop(ctx, true),
          ),
        ],
      ),
    );

    if (confirmed == true) {
      setState(() => _isProcessing = true);
      final success = await _dataService.deleteCloudData();
      if (mounted) {
        setState(() => _isProcessing = false);
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(success
                ? SettingsStrings.t('cloud_deleted_success', lang)
                : 'Erreur lors de la suppression.'),
            backgroundColor: success ? colors.success : colors.error,
          ),
        );
      }
    }
  }

  Future<void> _deleteAccount() async {
    final colors = context.sdColors;
    final lang = SettingsService.instance.languageCode;
    final controller = TextEditingController();

    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (context, setDialogState) {
          final isMatch = controller.text.trim().toUpperCase() == 'SUPPRIMER' ||
              controller.text.trim().toUpperCase() == 'DELETE';

          return AlertDialog(
            backgroundColor: colors.surface,
            shape: RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(SDRadius.lg + 2),
              side: BorderSide(color: colors.borderMedium, width: 0.8),
            ),
            title: Row(
              children: [
                Icon(Icons.warning_amber_rounded, color: colors.error, size: 24),
                const SizedBox(width: SDSpacing.sm),
                Expanded(
                  child: Text(
                    SettingsStrings.t('delete_account_title', lang),
                    style: TextStyle(
                      color: colors.error,
                      fontSize: 17,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                ),
              ],
            ),
            content: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  SettingsStrings.t('delete_account_confirm', lang),
                  style: TextStyle(
                    color: colors.textSecondary,
                    fontSize: 13,
                    height: 1.4,
                  ),
                ),
                const SizedBox(height: SDSpacing.lg),
                SDTextField(
                  controller: controller,
                  label: SettingsStrings.t('delete_account_type_confirm', lang),
                  hintText: 'SUPPRIMER',
                  onChanged: (_) => setDialogState(() {}),
                ),
              ],
            ),
            actions: [
              SDButton(
                label: SettingsStrings.t('cancel', lang),
                variant: SDButtonVariant.ghost,
                size: SDButtonSize.sm,
                onPressed: () => Navigator.pop(ctx, false),
              ),
              SDButton(
                label: SettingsStrings.t('delete_account_btn', lang),
                variant: SDButtonVariant.danger,
                size: SDButtonSize.sm,
                onPressed: isMatch ? () => Navigator.pop(ctx, true) : null,
              ),
            ],
          );
        },
      ),
    );

    controller.dispose();

    if (confirmed == true) {
      setState(() => _isProcessing = true);
      final success = await _dataService.deleteAccount();
      if (mounted) {
        setState(() => _isProcessing = false);
        if (success) {
          Navigator.of(context).popUntil((route) => route.isFirst);
        } else {
          ScaffoldMessenger.of(context).showSnackBar(
            SnackBar(
              content: const Text('Échec de la suppression du compte.'),
              backgroundColor: colors.error,
            ),
          );
        }
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final colors = context.sdColors;
    final lang = SettingsService.instance.languageCode;

    return Scaffold(
      backgroundColor: colors.background,
      appBar: AppBar(
        backgroundColor: colors.surface,
        elevation: 0,
        title: Text(
          SettingsStrings.t('data_title', lang),
          style: TextStyle(
            fontSize: 18,
            fontWeight: FontWeight.w700,
            color: colors.textPrimary,
          ),
        ),
      ),
      body: Stack(
        children: [
          Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: SDBreakpoints.contentMaxWidth),
              child: ListView(
                padding: const EdgeInsets.symmetric(
                  horizontal: SDSpacing.lg,
                  vertical: SDSpacing.xl,
                ),
                children: [
                  _buildCard(
                    colors: colors,
                    icon: Icons.cleaning_services_rounded,
                    iconColor: colors.accent,
                    title: SettingsStrings.t('cache_title', lang),
                    description: SettingsStrings.t('cache_desc', lang),
                    trailingWidget: _isLoadingCache
                        ? SizedBox(
                            width: 16,
                            height: 16,
                            child: CircularProgressIndicator(
                              strokeWidth: 2,
                              color: colors.accent,
                            ),
                          )
                        : Text(
                            '${SettingsStrings.t('cache_size', lang)} : ${DataControlService.formatBytes(_cacheSizeBytes)}',
                            style: TextStyle(
                              color: colors.textSecondary,
                              fontSize: 12,
                              fontWeight: FontWeight.w600,
                            ),
                          ),
                    actionButton: SDButton(
                      label: SettingsStrings.t('clear_cache_btn', lang),
                      icon: Icons.delete_sweep_rounded,
                      variant: SDButtonVariant.secondary,
                      fullWidth: true,
                      onPressed: _isProcessing ? null : _clearCache,
                    ),
                  ),
                  const SizedBox(height: SDSpacing.lg),

                  _buildCard(
                    colors: colors,
                    icon: Icons.phone_android_rounded,
                    iconColor: colors.textSecondary,
                    title: SettingsStrings.t('clear_local_title', lang),
                    description: SettingsStrings.t('clear_local_desc', lang),
                    actionButton: SDButton(
                      label: SettingsStrings.t('clear_local_btn', lang),
                      icon: Icons.phonelink_erase_rounded,
                      variant: SDButtonVariant.secondary,
                      fullWidth: true,
                      onPressed: _isProcessing ? null : _clearLocalData,
                    ),
                  ),
                  const SizedBox(height: SDSpacing.lg),

                  _buildCard(
                    colors: colors,
                    icon: Icons.share_rounded,
                    iconColor: colors.accent,
                    title: SettingsStrings.t('shared_links', lang),
                    description: SettingsStrings.t('shared_links_desc', lang),
                    actionButton: SDButton(
                      label: SettingsStrings.t('manage_links', lang),
                      icon: Icons.arrow_forward_rounded,
                      variant: SDButtonVariant.secondary,
                      fullWidth: true,
                      onPressed: _isProcessing
                          ? null
                          : () {
                              Navigator.push(
                                context,
                                MaterialPageRoute(
                                    builder: (_) => const SharedLinksScreen()),
                              );
                            },
                    ),
                  ),
                  const SizedBox(height: SDSpacing.xxl),

                  Text(
                    'ZONE DE DANGER',
                    style: TextStyle(
                      color: colors.error,
                      fontSize: 12,
                      fontWeight: FontWeight.w700,
                      letterSpacing: 0.8,
                    ),
                  ),
                  const SizedBox(height: SDSpacing.sm + 2),

                  _buildDangerCard(
                    colors: colors,
                    icon: Icons.cloud_off_rounded,
                    title: SettingsStrings.t('delete_cloud_title', lang),
                    description: SettingsStrings.t('delete_cloud_desc', lang),
                    buttonLabel: SettingsStrings.t('delete_cloud_btn', lang),
                    onTap: _deleteCloudData,
                  ),
                  const SizedBox(height: SDSpacing.lg),

                  _buildDangerCard(
                    colors: colors,
                    icon: Icons.person_remove_rounded,
                    title: SettingsStrings.t('delete_account_title', lang),
                    description: SettingsStrings.t('delete_account_desc', lang),
                    buttonLabel: SettingsStrings.t('delete_account_btn', lang),
                    onTap: _deleteAccount,
                  ),
                ],
              ),
            ),
          ),
          if (_isProcessing)
            Container(
              color: Colors.black54,
              child: Center(
                child: CircularProgressIndicator(color: colors.accent),
              ),
            ),
        ],
      ),
    );
  }

  Widget _buildCard({
    required SDChatPaletteExtension colors,
    required IconData icon,
    required Color iconColor,
    required String title,
    required String description,
    Widget? trailingWidget,
    required Widget actionButton,
  }) {
    return SDCard(
      padding: const EdgeInsets.all(SDSpacing.lg),
      borderRadius: SDRadius.md,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Container(
                padding: const EdgeInsets.all(SDSpacing.sm),
                decoration: BoxDecoration(
                  color: iconColor.withValues(alpha: 0.12),
                  borderRadius: BorderRadius.circular(SDRadius.sm + 2),
                ),
                child: Icon(icon, color: iconColor, size: 20),
              ),
              const SizedBox(width: SDSpacing.md),
              Expanded(
                child: Text(
                  title,
                  style: TextStyle(
                    fontSize: 15,
                    fontWeight: FontWeight.w600,
                    color: colors.textPrimary,
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: SDSpacing.sm + 2),
          Text(
            description,
            style: TextStyle(
              fontSize: 13,
              color: colors.textSecondary,
              height: 1.4,
            ),
          ),
          if (trailingWidget != null) ...[
            const SizedBox(height: SDSpacing.sm + 2),
            trailingWidget,
          ],
          const SizedBox(height: SDSpacing.md + 2),
          actionButton,
        ],
      ),
    );
  }

  Widget _buildDangerCard({
    required SDChatPaletteExtension colors,
    required IconData icon,
    required String title,
    required String description,
    required String buttonLabel,
    required VoidCallback onTap,
  }) {
    return Container(
      padding: const EdgeInsets.all(SDSpacing.lg),
      decoration: BoxDecoration(
        color: colors.surface,
        borderRadius: BorderRadius.circular(SDRadius.md),
        border: Border.all(color: colors.error.withValues(alpha: 0.35), width: 0.8),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Container(
                padding: const EdgeInsets.all(SDSpacing.sm),
                decoration: BoxDecoration(
                  color: colors.error.withValues(alpha: 0.12),
                  borderRadius: BorderRadius.circular(SDRadius.sm + 2),
                ),
                child: Icon(icon, color: colors.error, size: 20),
              ),
              const SizedBox(width: SDSpacing.md),
              Expanded(
                child: Text(
                  title,
                  style: TextStyle(
                    fontSize: 15,
                    fontWeight: FontWeight.w600,
                    color: colors.error,
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: SDSpacing.sm + 2),
          Text(
            description,
            style: TextStyle(
              fontSize: 13,
              color: colors.textSecondary,
              height: 1.4,
            ),
          ),
          const SizedBox(height: SDSpacing.md + 2),
          SDButton(
            label: buttonLabel,
            icon: Icons.delete_forever_rounded,
            variant: SDButtonVariant.danger,
            fullWidth: true,
            onPressed: _isProcessing ? null : onTap,
          ),
        ],
      ),
    );
  }
}
