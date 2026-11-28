import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';
import '../../../core/i18n/settings_strings.dart';
import '../../../core/services/auth_service.dart';
import '../../../core/services/settings_service.dart';
import '../../../core/theme/sd_chat_palette_extension.dart';
import '../../../core/theme/sd_chat_tokens.dart';
import '../../../shared/widgets/sd_avatar.dart';
import '../../../shared/widgets/sd_button.dart';
import '../../../shared/widgets/sd_card.dart';
import '../../../shared/widgets/sd_sheet_header.dart';
import '../../../shared/widgets/sd_text_field.dart';
import '../services/profile_service.dart';

class AccountSettingsScreen extends StatefulWidget {
  const AccountSettingsScreen({super.key});

  @override
  State<AccountSettingsScreen> createState() => _AccountSettingsScreenState();
}

class _AccountSettingsScreenState extends State<AccountSettingsScreen> {
  final _nameController = TextEditingController();
  final _profileService = ProfileService.instance;
  final _auth = AuthService();

  bool _isLoading = true;
  bool _isSaving = false;
  bool _isUploadingAvatar = false;
  String? _loadError;
  String? _avatarUrl;
  String? _email;
  String? _authProvider;
  String? _subscriptionPlan;
  String? _role;

  @override
  void initState() {
    super.initState();
    _loadProfile();
  }

  @override
  void dispose() {
    _nameController.dispose();
    super.dispose();
  }

  String _resolveAuthProvider(Map<String, dynamic>? data) {
    final fromApi = data?['auth_provider'] as String?;
    if (fromApi != null && fromApi.trim().isNotEmpty) {
      return fromApi.trim();
    }
    if (_auth.isWebCookieSession) {
      return 'SD ID';
    }
    final metaProvider = _auth.currentUser?.appMetadata['provider'] as String?;
    if (metaProvider != null && metaProvider.trim().isNotEmpty) {
      final p = metaProvider.trim().toLowerCase();
      if (p == 'google') return 'Google';
      if (p == 'email') return 'Email';
      return metaProvider.trim();
    }
    return 'Non renseigné';
  }

  Future<void> _loadProfile() async {
    if (mounted) {
      setState(() {
        _isLoading = true;
        _loadError = null;
      });
    }
    final data = await _profileService.fetchProfile();
    if (mounted) {
      setState(() {
        _isLoading = false;
        if (data != null) {
          _loadError = null;
          _nameController.text =
              data['full_name'] as String? ?? _auth.currentUserName ?? '';
          _avatarUrl = data['avatar_url'] as String? ?? _auth.currentAvatarUrl;
          _email = data['email'] as String? ?? _auth.currentUserEmail;
          _authProvider = _resolveAuthProvider(data);
          final rawTier =
              (data['tier'] as String?) ?? (data['subscription_plan'] as String?);
          _subscriptionPlan = (rawTier != null && rawTier.trim().isNotEmpty)
              ? rawTier.toLowerCase()
              : 'free';
          _role = data['role'] as String? ?? 'user';
        } else {
          _loadError = _profileService.lastError;
          _nameController.text = _auth.currentUserName ?? '';
          _avatarUrl = _auth.currentAvatarUrl;
          _email = _auth.currentUserEmail;
          _authProvider = _resolveAuthProvider(null);
          _subscriptionPlan = 'free';
          _role = 'user';
        }
      });
    }
  }

  Future<void> _pickAndUploadAvatar(ImageSource source) async {
    final colors = context.sdColors;
    Navigator.pop(context);
    final picked = await _profileService.pickImage(source);
    if (picked == null) return;

    setState(() {
      _isUploadingAvatar = true;
    });

    final newUrl = await _profileService.uploadAvatar(picked);
    if (mounted) {
      setState(() {
        _isUploadingAvatar = false;
        if (newUrl != null) {
          _avatarUrl = newUrl;
        }
      });

      final lang = SettingsService.instance.languageCode;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(newUrl != null
              ? SettingsStrings.t('avatar_updated', lang)
              : 'Échec de l\'envoi de la photo.'),
          backgroundColor: newUrl != null ? colors.success : colors.error,
        ),
      );
    }
  }

  void _showAvatarSourcePicker() {
    final colors = context.sdColors;
    final lang = SettingsService.instance.languageCode;
    showModalBottomSheet(
      context: context,
      backgroundColor: colors.surface,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(SDRadius.xl)),
      ),
      builder: (ctx) => SafeArea(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(
            SDSpacing.xl,
            SDSpacing.md,
            SDSpacing.xl,
            SDSpacing.xl,
          ),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              SDSheetHeader(
                title: SettingsStrings.t('edit_avatar', lang),
                icon: Icons.account_circle_outlined,
              ),
              const SizedBox(height: SDSpacing.lg),
              SDCard(
                variant: SDCardVariant.elevated,
                padding: const EdgeInsets.symmetric(
                  horizontal: SDSpacing.lg,
                  vertical: SDSpacing.md,
                ),
                borderRadius: SDRadius.md,
                semanticLabel: SettingsStrings.t('choose_gallery', lang),
                onTap: () => _pickAndUploadAvatar(ImageSource.gallery),
                child: Row(
                  children: [
                    Icon(Icons.photo_library_rounded, color: colors.accent),
                    const SizedBox(width: SDSpacing.md),
                    Expanded(
                      child: Text(
                        SettingsStrings.t('choose_gallery', lang),
                        style: TextStyle(
                          color: colors.textPrimary,
                          fontWeight: FontWeight.w500,
                        ),
                      ),
                    ),
                  ],
                ),
              ),
              const SizedBox(height: SDSpacing.sm + 2),
              SDCard(
                variant: SDCardVariant.elevated,
                padding: const EdgeInsets.symmetric(
                  horizontal: SDSpacing.lg,
                  vertical: SDSpacing.md,
                ),
                borderRadius: SDRadius.md,
                semanticLabel: SettingsStrings.t('take_photo', lang),
                onTap: () => _pickAndUploadAvatar(ImageSource.camera),
                child: Row(
                  children: [
                    Icon(Icons.camera_alt_rounded, color: colors.accent),
                    const SizedBox(width: SDSpacing.md),
                    Expanded(
                      child: Text(
                        SettingsStrings.t('take_photo', lang),
                        style: TextStyle(
                          color: colors.textPrimary,
                          fontWeight: FontWeight.w500,
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }

  Future<void> _saveName() async {
    final colors = context.sdColors;
    final newName = _nameController.text.trim();
    if (newName.isEmpty) return;

    setState(() {
      _isSaving = true;
    });

    final success = await _profileService.updateProfile(fullName: newName);
    if (mounted) {
      setState(() {
        _isSaving = false;
      });

      final lang = SettingsService.instance.languageCode;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(success
              ? SettingsStrings.t('name_updated', lang)
              : 'Échec de la mise à jour.'),
          backgroundColor: success ? colors.success : colors.error,
        ),
      );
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
          SettingsStrings.t('account_title', lang),
          style: TextStyle(
            fontSize: 18,
            fontWeight: FontWeight.w700,
            color: colors.textPrimary,
          ),
        ),
      ),
      body: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: SDBreakpoints.contentMaxWidth),
          child: _isLoading
              ? Center(child: CircularProgressIndicator(color: colors.accent))
              : SingleChildScrollView(
                  padding: const EdgeInsets.symmetric(
                    horizontal: SDSpacing.xl,
                    vertical: SDSpacing.xxl,
                  ),
                  child: Column(
                    children: [
                      if (_loadError != null) ...[
                        SDCard(
                          variant: SDCardVariant.outlined,
                          padding: const EdgeInsets.symmetric(
                            horizontal: SDSpacing.md,
                            vertical: SDSpacing.sm,
                          ),
                          child: Row(
                            children: [
                              Icon(Icons.wifi_off_rounded, color: colors.warning, size: 18),
                              const SizedBox(width: SDSpacing.sm),
                              Expanded(
                                child: Text(
                                  _loadError!,
                                  style: TextStyle(color: colors.textSecondary, fontSize: 12),
                                ),
                              ),
                              TextButton(
                                onPressed: _loadProfile,
                                child: Text(
                                  'Réessayer',
                                  style: TextStyle(color: colors.accent, fontWeight: FontWeight.w600),
                                ),
                              ),
                            ],
                          ),
                        ),
                        const SizedBox(height: SDSpacing.lg),
                      ],
                      // Photo de profil avec bouton d'édition
                      Center(
                        child: Stack(
                          children: [
                            Container(
                              width: 100,
                              height: 100,
                              decoration: BoxDecoration(
                                shape: BoxShape.circle,
                                border: Border.all(color: colors.accent, width: 2),
                                boxShadow: [
                                  BoxShadow(
                                    color: colors.accent.withValues(alpha: 0.22),
                                    blurRadius: 16,
                                    spreadRadius: 2,
                                  ),
                                ],
                              ),
                              child: SDAvatar(
                                avatarUrl: _avatarUrl,
                                radius: 48,
                                iconSize: 52,
                              ),
                            ),
                            if (_isUploadingAvatar)
                              Positioned.fill(
                                child: Container(
                                  decoration: const BoxDecoration(
                                    shape: BoxShape.circle,
                                    color: Colors.black54,
                                  ),
                                  child: Center(
                                    child: CircularProgressIndicator(
                                      strokeWidth: 2,
                                      color: colors.accent,
                                    ),
                                  ),
                                ),
                              ),
                            Positioned(
                              bottom: 0,
                              right: 0,
                              child: Semantics(
                                button: true,
                                label: SettingsStrings.t('edit_avatar', lang),
                                child: Tooltip(
                                  message: SettingsStrings.t('edit_avatar', lang),
                                  child: InkWell(
                                    onTap: _showAvatarSourcePicker,
                                    borderRadius: BorderRadius.circular(20),
                                    child: Container(
                                      padding: const EdgeInsets.all(SDSpacing.sm),
                                      decoration: BoxDecoration(
                                        color: colors.accent,
                                        shape: BoxShape.circle,
                                      ),
                                      child: Icon(
                                        Icons.camera_alt_rounded,
                                        size: 16,
                                        color: colors.onAccent,
                                      ),
                                    ),
                                  ),
                                ),
                              ),
                            ),
                          ],
                        ),
                      ),
                      const SizedBox(height: SDSpacing.sm + 2),
                      TextButton.icon(
                        onPressed: _showAvatarSourcePicker,
                        icon: Icon(Icons.edit_rounded, size: 16, color: colors.accent),
                        label: Text(
                          SettingsStrings.t('edit_avatar', lang),
                          style: TextStyle(
                            color: colors.accent,
                            fontSize: 13,
                            fontWeight: FontWeight.w600,
                          ),
                        ),
                      ),
                      const SizedBox(height: SDSpacing.xxl),

                      // Carte Informations
                      SDCard(
                        padding: const EdgeInsets.all(SDSpacing.xl),
                        borderRadius: SDRadius.lg,
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              SettingsStrings.t('full_name', lang),
                              style: TextStyle(
                                fontSize: 13,
                                fontWeight: FontWeight.w600,
                                color: colors.textSecondary,
                              ),
                            ),
                            const SizedBox(height: SDSpacing.sm),
                            Row(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Expanded(
                                  child: SDTextField(
                                    controller: _nameController,
                                    hintText: SettingsStrings.t('full_name', lang),
                                    enabled: !_isSaving,
                                  ),
                                ),
                                const SizedBox(width: SDSpacing.sm + 2),
                                SDButton(
                                  label: SettingsStrings.t('save', lang),
                                  isLoading: _isSaving,
                                  onPressed: _isSaving ? null : _saveName,
                                ),
                              ],
                            ),
                            const SizedBox(height: SDSpacing.xl),
                            Divider(color: colors.border, height: 1),
                            const SizedBox(height: SDSpacing.lg),

                            // Email
                            Text(
                              SettingsStrings.t('email', lang),
                              style: TextStyle(
                                fontSize: 13,
                                fontWeight: FontWeight.w600,
                                color: colors.textSecondary,
                              ),
                            ),
                            const SizedBox(height: 6),
                            Container(
                              width: double.infinity,
                              padding: const EdgeInsets.symmetric(
                                horizontal: SDSpacing.md + 2,
                                vertical: SDSpacing.md,
                              ),
                              decoration: BoxDecoration(
                                color: colors.surfaceSecondary,
                                borderRadius: BorderRadius.circular(SDRadius.sm + 2),
                                border: Border.all(color: colors.border),
                              ),
                              child: Text(
                                _email ?? 'Non renseigné',
                                style: TextStyle(color: colors.textMuted, fontSize: 14),
                              ),
                            ),
                            const SizedBox(height: SDSpacing.xl),

                            // Méthode de connexion & Plan
                            Row(
                              children: [
                                Expanded(
                                  child: Column(
                                    crossAxisAlignment: CrossAxisAlignment.start,
                                    children: [
                                      Text(
                                        SettingsStrings.t('auth_provider', lang),
                                        style: TextStyle(
                                          fontSize: 12,
                                          color: colors.textSecondary,
                                          fontWeight: FontWeight.w600,
                                        ),
                                      ),
                                      const SizedBox(height: 6),
                                      Container(
                                        padding: const EdgeInsets.symmetric(
                                          horizontal: SDSpacing.md,
                                          vertical: SDSpacing.sm + 2,
                                        ),
                                        decoration: BoxDecoration(
                                          color: colors.surfaceSecondary,
                                          borderRadius:
                                              BorderRadius.circular(SDRadius.sm + 2),
                                          border: Border.all(color: colors.border),
                                        ),
                                        child: Row(
                                          children: [
                                            Icon(
                                              _authProvider
                                                          ?.toLowerCase()
                                                          .contains('google') ==
                                                      true
                                                  ? Icons.g_mobiledata_rounded
                                                  : Icons.mail_outline_rounded,
                                              color: colors.accent,
                                              size: 20,
                                            ),
                                            const SizedBox(width: SDSpacing.sm),
                                            Expanded(
                                              child: Text(
                                                _authProvider ?? 'Non renseigné',
                                                style: TextStyle(
                                                  color: colors.textPrimary,
                                                  fontSize: 13,
                                                  fontWeight: FontWeight.w500,
                                                ),
                                                overflow: TextOverflow.ellipsis,
                                              ),
                                            ),
                                          ],
                                        ),
                                      ),
                                    ],
                                  ),
                                ),
                                const SizedBox(width: SDSpacing.md),
                                Expanded(
                                  child: Column(
                                    crossAxisAlignment: CrossAxisAlignment.start,
                                    children: [
                                      Text(
                                        'Plan actif',
                                        style: TextStyle(
                                          fontSize: 12,
                                          color: colors.textSecondary,
                                          fontWeight: FontWeight.w600,
                                        ),
                                      ),
                                      const SizedBox(height: 6),
                                      Container(
                                        padding: const EdgeInsets.symmetric(
                                          horizontal: SDSpacing.md,
                                          vertical: SDSpacing.sm + 2,
                                        ),
                                        decoration: BoxDecoration(
                                          color: colors.surfaceSecondary,
                                          borderRadius:
                                              BorderRadius.circular(SDRadius.sm + 2),
                                          border: Border.all(color: colors.border),
                                        ),
                                        child: Row(
                                          children: [
                                            Icon(
                                              Icons.workspace_premium_rounded,
                                              color: colors.accent,
                                              size: 18,
                                            ),
                                            const SizedBox(width: SDSpacing.sm),
                                            Expanded(
                                              child: Text(
                                                _role == 'admin'
                                                    ? 'Admin SD'
                                                    : (_subscriptionPlan == 'premium'
                                                        ? 'SD Premium'
                                                        : 'SD Gratuit'),
                                                style: TextStyle(
                                                  color: colors.textPrimary,
                                                  fontSize: 13,
                                                  fontWeight: FontWeight.w500,
                                                ),
                                                overflow: TextOverflow.ellipsis,
                                              ),
                                            ),
                                          ],
                                        ),
                                      ),
                                    ],
                                  ),
                                ),
                              ],
                            ),
                          ],
                        ),
                      ),
                    ],
                  ),
                ),
        ),
      ),
    );
  }
}
