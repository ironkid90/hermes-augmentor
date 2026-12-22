window.__ModuleLoader__.load({
  id: '@local/hermes-augmentor',
  factory(require) {
    const React = require('react');
    const h = React.createElement;

    function AugmentorBadge() {
      return h(
        'span',
        {
          className: 'ha-composer-badge',
          title: 'Hermes Augmentor active: /mode (MoA, SWE, Shannon) · /pflow (DAG review/approve/advance) · Playwright MCP on-demand',
          style: {
            display: 'inline-flex',
            alignItems: 'center',
            gap: '6px',
            padding: '2px 8px',
            borderRadius: '999px',
            fontSize: '11px',
            lineHeight: '16px',
            color: 'var(--dsw-alias-label-secondary)',
            background: 'var(--dsw-alias-bg-layer-1)',
            border: '1px solid var(--dsw-alias-border-l1)',
            userSelect: 'none',
          },
        },
        h('span', {
          'aria-hidden': true,
          style: {
            width: '6px',
            height: '6px',
            borderRadius: '50%',
            background: 'var(--dsw-alias-state-success-primary)',
            display: 'inline-block',
          },
        }),
        'Augmentor · /mode · /pflow'
      );
    }

    return {
      inject: ['slots'],
      apply(ctx) {
        ctx.slots.inject('conversation.composer.dock', () =>
          ctx.slots.register(
            {
              name: 'conversation.composer.dock',
              id: 'hermes-augmentor-badge',
              order: 12,
            },
            AugmentorBadge
          )
        );
      },
    };
  },
});
