import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import '../../../core/services/auth_service.dart';
import '../../../core/theme/sd_chat_palette_extension.dart';
import '../../../core/theme/sd_chat_tokens.dart';
import '../../../shared/widgets/sd_button.dart';
import '../../../shared/widgets/sd_card.dart';
import '../../../shared/widgets/sd_chat_logo_widget.dart';

class LoginScreen extends StatefulWidget {
  const LoginScreen({super.key});

  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  final AuthService _auth = AuthService();
  final GlobalKey<FormState> _formKey = GlobalKey<FormState>();

  final TextEditingController _fullNameController = TextEditingController();
  final TextEditingController _emailController = TextEditingController();
  final TextEditingController _passwordController = TextEditingController();
  final TextEditingController _confirmPasswordController = TextEditingController();

  bool _isSignUp = false;
  bool _isLoading = false;
  bool _obscurePassword = true;
  bool _obscureConfirmPassword = true;
  String? _errorMessage;
  String? _successMessage;

  @override
  void dispose() {
    _fullNameController.dispose();
    _emailController.dispose();
    _passwordController.dispose();
    _confirmPasswordController.dispose();
    super.dispose();
  }

  void _toggleAuthMode(bool isSignUp) {
    if (_isSignUp == isSignUp || _isLoading) return;
    HapticFeedback.selectionClick();
    setState(() {
      _isSignUp = isSignUp;
      _errorMessage = null;
      _successMessage = null;
    });
  }

  Future<void> _handleEmailAuth() async {
    if (!_formKey.currentState!.validate()) return;

    HapticFeedback.lightImpact();
    setState(() {
      _isLoading = true;
      _errorMessage = null;
      _successMessage = null;
    });

    try {
      if (_isSignUp) {
        await _auth.signUpWithEmail(
          email: _emailController.text,
          password: _passwordController.text,
          fullName: _fullNameController.text,
        );
      } else {
        await _auth.signInWithEmail(
          email: _emailController.text,
          password: _passwordController.text,
        );
      }
    } catch (e) {
      final msg = e.toString().replaceFirst('Exception: ', '');
      if (mounted) {
        setState(() {
          _errorMessage = msg;
        });
      }
    } finally {
      if (mounted) {
        setState(() {
          _isLoading = false;
        });
      }
    }
  }

  Future<void> _handleSdIdAuth() async {
    if (_isLoading) return;
    HapticFeedback.mediumImpact();
    setState(() {
      _isLoading = true;
      _errorMessage = null;
      _successMessage = null;
    });
    try {
      await _auth.signInWithSdId();
    } catch (e) {
      if (mounted) {
        setState(() {
          _errorMessage = e.toString().replaceFirst('Exception: ', '');
        });
      }
    } finally {
      if (mounted) {
        setState(() {
          _isLoading = false;
        });
      }
    }
  }

  Future<void> _handleGoogleAuth() async {
    if (_isLoading) return;
    HapticFeedback.lightImpact();
    setState(() {
      _isLoading = true;
      _errorMessage = null;
      _successMessage = null;
    });
    try {
      await _auth.signInWithGoogle();
    } catch (e) {
      if (mounted) {
        setState(() {
          _errorMessage = e.toString().replaceFirst('Exception: ', '');
        });
      }
    } finally {
      if (mounted) {
        setState(() {
          _isLoading = false;
        });
      }
    }
  }

  InputDecoration _buildInputDecoration(
    SDChatPaletteExtension colors, {
    required String hintText,
    required IconData prefixIcon,
    Widget? suffixIcon,
  }) {
    final radius = BorderRadius.circular(SDRadius.md);
    return InputDecoration(
      filled: true,
      fillColor: colors.surfaceSecondary,
      hintText: hintText,
      hintStyle: TextStyle(
        color: colors.textMuted,
        fontSize: 14,
      ),
      prefixIcon: Icon(prefixIcon, color: colors.textSecondary, size: 19),
      suffixIcon: suffixIcon,
      errorStyle: TextStyle(color: colors.error, fontSize: 12),
      contentPadding: const EdgeInsets.symmetric(
        horizontal: SDSpacing.lg,
        vertical: SDSpacing.md + 2,
      ),
      border: OutlineInputBorder(
        borderRadius: radius,
        borderSide: BorderSide(color: colors.borderMedium, width: 1),
      ),
      enabledBorder: OutlineInputBorder(
        borderRadius: radius,
        borderSide: BorderSide(color: colors.borderMedium, width: 1),
      ),
      focusedBorder: OutlineInputBorder(
        borderRadius: radius,
        borderSide: BorderSide(color: colors.accent, width: 1.5),
      ),
      errorBorder: OutlineInputBorder(
        borderRadius: radius,
        borderSide: BorderSide(color: colors.error, width: 1),
      ),
      focusedErrorBorder: OutlineInputBorder(
        borderRadius: radius,
        borderSide: BorderSide(color: colors.error, width: 1.5),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final colors = context.sdColors;
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final reduceMotion = context.sdReduceMotion;
    final sdIdColor = isDark ? const Color(0xFF00E5FF) : const Color(0xFF007EA7);

    return Scaffold(
      backgroundColor: colors.background,
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.symmetric(
              horizontal: SDSpacing.xl,
              vertical: SDSpacing.xl,
            ),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 440),
              child: Column(
                mainAxisAlignment: MainAxisAlignment.center,
                children: [
                  // Emblème officiel SD CHAT AI
                  Container(
                    width: 80,
                    height: 80,
                    decoration: BoxDecoration(
                      color: colors.surface,
                      shape: BoxShape.circle,
                      border: Border.all(
                        color: colors.accent.withValues(alpha: 0.45),
                        width: 1.5,
                      ),
                      boxShadow: [
                        BoxShadow(
                          color: colors.accent.withValues(alpha: 0.18),
                          blurRadius: 32,
                          spreadRadius: 4,
                        ),
                      ],
                    ),
                    child: const Center(
                      child: SDChatLogo(
                        size: 46,
                        withGlow: false,
                      ),
                    ),
                  ),
                  const SizedBox(height: SDSpacing.xl - 4),

                  // Titre & Signature
                  Text(
                    'SD CHAT AI',
                    style: TextStyle(
                      fontSize: 24,
                      fontWeight: FontWeight.w700,
                      letterSpacing: -0.5,
                      color: colors.textPrimary,
                    ),
                  ),
                  const SizedBox(height: SDSpacing.xs + 2),
                  Text(
                    'L\'intelligence conversationnelle souveraine et avancée',
                    textAlign: TextAlign.center,
                    style: TextStyle(
                      fontSize: 13.5,
                      color: colors.textSecondary,
                      height: 1.4,
                    ),
                  ),
                  const SizedBox(height: SDSpacing.xxl - 4),

                  // Carte principale d'authentification
                  SDCard(
                    padding: const EdgeInsets.all(SDSpacing.xl),
                    borderRadius: SDRadius.lg,
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        // Sélecteur Mode : Connexion / Créer un compte
                        Container(
                          padding: const EdgeInsets.all(SDSpacing.xs),
                          decoration: BoxDecoration(
                            color: colors.surfaceSecondary,
                            borderRadius: BorderRadius.circular(SDRadius.md),
                            border: Border.all(color: colors.border, width: 0.8),
                          ),
                          child: Row(
                            children: [
                              Expanded(
                                child: Semantics(
                                  button: true,
                                  selected: !_isSignUp,
                                  label: 'Mode Connexion',
                                  child: InkWell(
                                    onTap: () => _toggleAuthMode(false),
                                    borderRadius: BorderRadius.circular(SDRadius.sm + 2),
                                    child: AnimatedContainer(
                                      duration: reduceMotion ? Duration.zero : SDMotion.normal,
                                      curve: SDMotion.curve,
                                      padding: const EdgeInsets.symmetric(vertical: 10),
                                      decoration: BoxDecoration(
                                        color: !_isSignUp ? colors.surface : Colors.transparent,
                                        borderRadius: BorderRadius.circular(SDRadius.sm + 2),
                                        border: !_isSignUp
                                            ? Border.all(
                                                color: colors.accent.withValues(alpha: 0.35),
                                                width: 1,
                                              )
                                            : null,
                                      ),
                                      child: Center(
                                        child: Text(
                                          'Connexion',
                                          style: TextStyle(
                                            color: !_isSignUp
                                                ? colors.accent
                                                : colors.textSecondary,
                                            fontWeight:
                                                !_isSignUp ? FontWeight.w600 : FontWeight.w500,
                                            fontSize: 14,
                                          ),
                                        ),
                                      ),
                                    ),
                                  ),
                                ),
                              ),
                              Expanded(
                                child: Semantics(
                                  button: true,
                                  selected: _isSignUp,
                                  label: 'Mode Créer un compte',
                                  child: InkWell(
                                    onTap: () => _toggleAuthMode(true),
                                    borderRadius: BorderRadius.circular(SDRadius.sm + 2),
                                    child: AnimatedContainer(
                                      duration: reduceMotion ? Duration.zero : SDMotion.normal,
                                      curve: SDMotion.curve,
                                      padding: const EdgeInsets.symmetric(vertical: 10),
                                      decoration: BoxDecoration(
                                        color: _isSignUp ? colors.surface : Colors.transparent,
                                        borderRadius: BorderRadius.circular(SDRadius.sm + 2),
                                        border: _isSignUp
                                            ? Border.all(
                                                color: colors.accent.withValues(alpha: 0.35),
                                                width: 1,
                                              )
                                            : null,
                                      ),
                                      child: Center(
                                        child: Text(
                                          'Créer un compte',
                                          style: TextStyle(
                                            color: _isSignUp
                                                ? colors.accent
                                                : colors.textSecondary,
                                            fontWeight:
                                                _isSignUp ? FontWeight.w600 : FontWeight.w500,
                                            fontSize: 14,
                                          ),
                                        ),
                                      ),
                                    ),
                                  ),
                                ),
                              ),
                            ],
                          ),
                        ),
                        const SizedBox(height: SDSpacing.xl - 4),

                        // Formulaire Email / Mot de passe
                        Form(
                          key: _formKey,
                          child: Column(
                            children: [
                              if (_isSignUp) ...[
                                Semantics(
                                  textField: true,
                                  label: 'Nom complet ou pseudonyme',
                                  child: TextFormField(
                                    controller: _fullNameController,
                                    enabled: !_isLoading,
                                    textInputAction: TextInputAction.next,
                                    style: TextStyle(color: colors.textPrimary, fontSize: 14),
                                    cursorColor: colors.accent,
                                    decoration: _buildInputDecoration(
                                      colors,
                                      hintText: 'Nom complet ou pseudonyme',
                                      prefixIcon: Icons.person_outline_rounded,
                                    ),
                                    validator: (value) {
                                      if (_isSignUp &&
                                          (value == null || value.trim().isEmpty)) {
                                        return 'Veuillez saisir votre nom ou pseudo';
                                      }
                                      return null;
                                    },
                                  ),
                                ),
                                const SizedBox(height: SDSpacing.md + 2),
                              ],

                              Semantics(
                                textField: true,
                                label: 'Adresse email',
                                child: TextFormField(
                                  controller: _emailController,
                                  enabled: !_isLoading,
                                  keyboardType: TextInputType.emailAddress,
                                  textInputAction: TextInputAction.next,
                                  style: TextStyle(color: colors.textPrimary, fontSize: 14),
                                  cursorColor: colors.accent,
                                  decoration: _buildInputDecoration(
                                    colors,
                                    hintText: 'Adresse email',
                                    prefixIcon: Icons.alternate_email_rounded,
                                  ),
                                  validator: (value) {
                                    if (value == null || value.trim().isEmpty) {
                                      return 'Veuillez saisir votre adresse email';
                                    }
                                    if (!RegExp(r'^[\w-\.]+@([\w-]+\.)+[\w-]{2,4}$')
                                        .hasMatch(value.trim())) {
                                      return 'Adresse email invalide';
                                    }
                                    return null;
                                  },
                                ),
                              ),
                              const SizedBox(height: SDSpacing.md + 2),

                              Semantics(
                                textField: true,
                                label: 'Mot de passe',
                                child: TextFormField(
                                  controller: _passwordController,
                                  enabled: !_isLoading,
                                  obscureText: _obscurePassword,
                                  textInputAction: _isSignUp
                                      ? TextInputAction.next
                                      : TextInputAction.done,
                                  onFieldSubmitted: (_) {
                                    if (!_isSignUp && !_isLoading) {
                                      _handleEmailAuth();
                                    }
                                  },
                                  style: TextStyle(color: colors.textPrimary, fontSize: 14),
                                  cursorColor: colors.accent,
                                  decoration: _buildInputDecoration(
                                    colors,
                                    hintText: 'Mot de passe (min. 6 caractères)',
                                    prefixIcon: Icons.lock_outline_rounded,
                                    suffixIcon: IconButton(
                                      tooltip: _obscurePassword
                                          ? 'Afficher le mot de passe'
                                          : 'Masquer le mot de passe',
                                      icon: Icon(
                                        _obscurePassword
                                            ? Icons.visibility_outlined
                                            : Icons.visibility_off_outlined,
                                        color: colors.textMuted,
                                        size: 19,
                                      ),
                                      onPressed: () => setState(
                                          () => _obscurePassword = !_obscurePassword),
                                    ),
                                  ),
                                  validator: (value) {
                                    if (value == null || value.isEmpty) {
                                      return 'Veuillez saisir votre mot de passe';
                                    }
                                    if (value.length < 6) {
                                      return 'Le mot de passe doit comporter au moins 6 caractères';
                                    }
                                    return null;
                                  },
                                ),
                              ),
                              const SizedBox(height: SDSpacing.md + 2),

                              if (_isSignUp) ...[
                                Semantics(
                                  textField: true,
                                  label: 'Confirmer le mot de passe',
                                  child: TextFormField(
                                    controller: _confirmPasswordController,
                                    enabled: !_isLoading,
                                    obscureText: _obscureConfirmPassword,
                                    textInputAction: TextInputAction.done,
                                    onFieldSubmitted: (_) {
                                      if (!_isLoading) _handleEmailAuth();
                                    },
                                    style: TextStyle(color: colors.textPrimary, fontSize: 14),
                                    cursorColor: colors.accent,
                                    decoration: _buildInputDecoration(
                                      colors,
                                      hintText: 'Confirmer le mot de passe',
                                      prefixIcon: Icons.lock_reset_rounded,
                                      suffixIcon: IconButton(
                                        tooltip: _obscureConfirmPassword
                                            ? 'Afficher la confirmation'
                                            : 'Masquer la confirmation',
                                        icon: Icon(
                                          _obscureConfirmPassword
                                              ? Icons.visibility_outlined
                                              : Icons.visibility_off_outlined,
                                          color: colors.textMuted,
                                          size: 19,
                                        ),
                                        onPressed: () => setState(() =>
                                            _obscureConfirmPassword = !_obscureConfirmPassword),
                                      ),
                                    ),
                                    validator: (value) {
                                      if (_isSignUp) {
                                        if (value == null || value.isEmpty) {
                                          return 'Veuillez confirmer votre mot de passe';
                                        }
                                        if (value != _passwordController.text) {
                                          return 'Les mots de passe ne correspondent pas';
                                        }
                                      }
                                      return null;
                                    },
                                  ),
                                ),
                                const SizedBox(height: SDSpacing.md + 2),
                              ],

                              // Message d'erreur
                              if (_errorMessage != null) ...[
                                Semantics(
                                  liveRegion: true,
                                  child: Container(
                                    width: double.infinity,
                                    padding: const EdgeInsets.symmetric(
                                      horizontal: SDSpacing.md + 2,
                                      vertical: SDSpacing.sm + 2,
                                    ),
                                    decoration: BoxDecoration(
                                      color: colors.error.withValues(alpha: 0.12),
                                      borderRadius: BorderRadius.circular(SDRadius.sm + 2),
                                      border: Border.all(
                                        color: colors.error.withValues(alpha: 0.4),
                                        width: 1,
                                      ),
                                    ),
                                    child: Row(
                                      children: [
                                        Icon(Icons.error_outline_rounded,
                                            color: colors.error, size: 18),
                                        const SizedBox(width: SDSpacing.sm),
                                        Expanded(
                                          child: Text(
                                            _errorMessage!,
                                            style: TextStyle(
                                              color: colors.error,
                                              fontSize: 12.5,
                                            ),
                                          ),
                                        ),
                                      ],
                                    ),
                                  ),
                                ),
                                const SizedBox(height: SDSpacing.md + 2),
                              ],

                              // Message de succès
                              if (_successMessage != null) ...[
                                Semantics(
                                  liveRegion: true,
                                  child: Container(
                                    width: double.infinity,
                                    padding: const EdgeInsets.symmetric(
                                      horizontal: SDSpacing.md + 2,
                                      vertical: SDSpacing.sm + 2,
                                    ),
                                    decoration: BoxDecoration(
                                      color: colors.success.withValues(alpha: 0.12),
                                      borderRadius: BorderRadius.circular(SDRadius.sm + 2),
                                      border: Border.all(
                                        color: colors.success.withValues(alpha: 0.4),
                                        width: 1,
                                      ),
                                    ),
                                    child: Row(
                                      children: [
                                        Icon(Icons.check_circle_outline_rounded,
                                            color: colors.success, size: 18),
                                        const SizedBox(width: SDSpacing.sm),
                                        Expanded(
                                          child: Text(
                                            _successMessage!,
                                            style: TextStyle(
                                              color: colors.success,
                                              fontSize: 12.5,
                                            ),
                                          ),
                                        ),
                                      ],
                                    ),
                                  ),
                                ),
                                const SizedBox(height: SDSpacing.md + 2),
                              ],

                              // Bouton principal Email / Mot de passe
                              SDButton(
                                label: _isSignUp ? 'Créer mon compte' : 'Se connecter',
                                icon: _isSignUp
                                    ? Icons.person_add_rounded
                                    : Icons.login_rounded,
                                size: SDButtonSize.lg,
                                fullWidth: true,
                                isLoading: _isLoading,
                                onPressed: _isLoading ? null : _handleEmailAuth,
                              ),
                              const SizedBox(height: SDSpacing.xl - 4),

                              // Séparateur "OU"
                              Row(
                                children: [
                                  Expanded(
                                      child: Divider(color: colors.borderMedium, thickness: 1)),
                                  Padding(
                                    padding: const EdgeInsets.symmetric(
                                        horizontal: SDSpacing.md),
                                    child: Text(
                                      'OU',
                                      style: TextStyle(
                                        color: colors.textMuted,
                                        fontSize: 12,
                                        fontWeight: FontWeight.w600,
                                      ),
                                    ),
                                  ),
                                  Expanded(
                                      child: Divider(color: colors.borderMedium, thickness: 1)),
                                ],
                              ),
                              const SizedBox(height: SDSpacing.lg),

                              // Bouton Officiel : Continuer avec SD ID (OAuth 2.1 + PKCE)
                              Semantics(
                                button: true,
                                enabled: !_isLoading,
                                excludeSemantics: true,
                                label: 'Continuer avec SD ID',
                                child: InkWell(
                                  onTap: _isLoading ? null : _handleSdIdAuth,
                                  borderRadius: BorderRadius.circular(SDRadius.md),
                                  child: Container(
                                    width: double.infinity,
                                    constraints: const BoxConstraints(minHeight: 48),
                                    padding: const EdgeInsets.symmetric(
                                      vertical: SDSpacing.md,
                                      horizontal: SDSpacing.lg,
                                    ),
                                    decoration: BoxDecoration(
                                      color: colors.surfaceSecondary,
                                      borderRadius: BorderRadius.circular(SDRadius.md),
                                      border: Border.all(
                                        color: sdIdColor.withValues(alpha: 0.65),
                                        width: 1.2,
                                      ),
                                    ),
                                    child: Row(
                                      mainAxisAlignment: MainAxisAlignment.center,
                                      children: [
                                        Container(
                                          width: 26,
                                          height: 26,
                                          decoration: BoxDecoration(
                                            color: sdIdColor.withValues(alpha: 0.14),
                                            borderRadius: BorderRadius.circular(7),
                                          ),
                                          child: Icon(
                                            Icons.fingerprint_rounded,
                                            color: sdIdColor,
                                            size: 18,
                                          ),
                                        ),
                                        const SizedBox(width: SDSpacing.sm + 2),
                                        Flexible(
                                          child: Text(
                                            'Continuer avec SD ID',
                                            overflow: TextOverflow.ellipsis,
                                            style: TextStyle(
                                              color: sdIdColor,
                                              fontSize: 14,
                                              fontWeight: FontWeight.w700,
                                              letterSpacing: 0.2,
                                            ),
                                          ),
                                        ),
                                      ],
                                    ),
                                  ),
                                ),
                              ),
                              const SizedBox(height: SDSpacing.md),

                              // Bouton Google Auth
                              SDButton(
                                label: 'Continuer avec Google',
                                icon: Icons.g_mobiledata_rounded,
                                variant: SDButtonVariant.secondary,
                                size: SDButtonSize.lg,
                                fullWidth: true,
                                onPressed: _isLoading ? null : _handleGoogleAuth,
                              ),
                            ],
                          ),
                        ),
                      ],
                    ),
                  ),

                  const SizedBox(height: SDSpacing.xxl),

                  // Footer Institutionnel SD
                  Text(
                    'SD — Build the Future with AI',
                    style: TextStyle(
                      color: colors.textMuted,
                      fontSize: 12,
                      letterSpacing: 0.5,
                    ),
                  ),
                  const SizedBox(height: SDSpacing.xs),
                  Text(
                    'Fondateur : Sekou Diaby',
                    style: TextStyle(
                      color: colors.textMuted,
                      fontSize: 11,
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}
