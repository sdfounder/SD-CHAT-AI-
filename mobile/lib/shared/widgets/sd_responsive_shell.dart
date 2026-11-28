import 'package:flutter/material.dart';
import '../../core/theme/sd_chat_palette_extension.dart';
import '../../core/theme/sd_chat_tokens.dart';

/// Shell adaptatif Mobile-First (< 720 px Drawer) et Tablette/Web (>= 720 px barre latérale rétractable).
/// Centre la zone principale dans [maxContentWidth] (780 px par défaut).
class SDResponsiveShell extends StatefulWidget {
  final Widget body;
  final Widget? sidebar;
  final Widget? title;
  final List<Widget>? actions;
  final Widget? bottomBar;
  final double maxContentWidth;
  final double sidebarWidth;
  final bool initialSidebarOpen;
  final bool floatingBottomBar;

  const SDResponsiveShell({
    super.key,
    required this.body,
    this.sidebar,
    this.title,
    this.actions,
    this.bottomBar,
    this.maxContentWidth = SDBreakpoints.contentMaxWidth,
    this.sidebarWidth = SDBreakpoints.sidebarWidth,
    this.initialSidebarOpen = true,
    this.floatingBottomBar = false,
  });

  @override
  State<SDResponsiveShell> createState() => _SDResponsiveShellState();
}

class _SDResponsiveShellState extends State<SDResponsiveShell> {
  late bool _sidebarOpen;

  @override
  void initState() {
    super.initState();
    _sidebarOpen = widget.initialSidebarOpen;
  }

  void _toggleSidebar() {
    setState(() => _sidebarOpen = !_sidebarOpen);
  }

  Widget _buildCenteredArea(Widget child) {
    return Align(
      alignment: Alignment.topCenter,
      child: ConstrainedBox(
        constraints: BoxConstraints(maxWidth: widget.maxContentWidth),
        child: child,
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final colors = context.sdColors;
    final reduceMotion = context.sdReduceMotion;

    return LayoutBuilder(
      builder: (context, constraints) {
        final isWide = constraints.maxWidth >= SDBreakpoints.tablet;

        if (!isWide) {
          return Scaffold(
            backgroundColor: colors.background,
            drawer: widget.sidebar != null
                ? Drawer(
                    backgroundColor: colors.surface,
                    child: SafeArea(child: widget.sidebar!),
                  )
                : null,
            appBar: AppBar(
              backgroundColor: colors.background,
              foregroundColor: colors.textPrimary,
              title: widget.title,
              actions: widget.actions,
            ),
            body: widget.floatingBottomBar && widget.bottomBar != null
                ? Stack(
                    children: [
                      Positioned.fill(child: _buildCenteredArea(widget.body)),
                      Positioned(
                        left: 0,
                        right: 0,
                        bottom: 0,
                        child: _buildCenteredArea(widget.bottomBar!),
                      ),
                    ],
                  )
                : Column(
                    children: [
                      Expanded(child: _buildCenteredArea(widget.body)),
                      if (widget.bottomBar != null) _buildCenteredArea(widget.bottomBar!),
                    ],
                  ),
          );
        }

        final hasSidebar = widget.sidebar != null;
        return Scaffold(
          backgroundColor: colors.background,
          body: Row(
            children: [
              if (hasSidebar)
                AnimatedContainer(
                  duration: reduceMotion ? Duration.zero : SDMotion.normal,
                  curve: SDMotion.curve,
                  width: _sidebarOpen ? widget.sidebarWidth : 0,
                  clipBehavior: Clip.hardEdge,
                  decoration: BoxDecoration(
                    color: colors.surface,
                    border: Border(
                      right: BorderSide(
                        color: _sidebarOpen ? colors.border : Colors.transparent,
                        width: 1,
                      ),
                    ),
                  ),
                  child: OverflowBox(
                    alignment: Alignment.topLeft,
                    minWidth: widget.sidebarWidth,
                    maxWidth: widget.sidebarWidth,
                    child: SafeArea(child: widget.sidebar!),
                  ),
                ),
              Expanded(
                child: Column(
                  children: [
                    Container(
                      height: kToolbarHeight,
                      padding: const EdgeInsets.symmetric(horizontal: SDSpacing.md),
                      decoration: BoxDecoration(
                        color: colors.background,
                        border: Border(bottom: BorderSide(color: colors.border, width: 1)),
                      ),
                      child: Row(
                        children: [
                          if (hasSidebar)
                            Semantics(
                              button: true,
                              label: _sidebarOpen
                                  ? 'Réduire le panneau latéral'
                                  : 'Afficher le panneau latéral',
                              child: IconButton(
                                tooltip: _sidebarOpen
                                    ? 'Réduire le panneau latéral'
                                    : 'Afficher le panneau latéral',
                                onPressed: _toggleSidebar,
                                icon: Icon(
                                  _sidebarOpen ? Icons.menu_open_rounded : Icons.menu_rounded,
                                  color: colors.textPrimary,
                                ),
                              ),
                            ),
                          if (widget.title != null) Expanded(child: widget.title!),
                          if (widget.title == null) const Spacer(),
                          if (widget.actions != null) ...widget.actions!,
                        ],
                      ),
                    ),
                    Expanded(child: _buildCenteredArea(widget.body)),
                    if (widget.bottomBar != null) _buildCenteredArea(widget.bottomBar!),
                  ],
                ),
              ),
            ],
          ),
        );
      },
    );
  }
}
