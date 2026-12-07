<script lang="ts">
  import type { CommercialUse } from '../api/types';
  import type { MessageKey } from '../i18n';
  import { freerModels, type ResultUse } from '../jobs/licence';
  import { dutiesOf, termsOf } from '../jobs/licence-terms';
  import { language, t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';
  import Icon from './Icon.svelte';
  import LicenceBadge from './LicenceBadge.svelte';

  // What each level lets the user do. It follows from the level alone, so it holds for any
  // licence; what a given licence adds is in its own text, which the panel links to.
  const RIGHTS = {
    allowed: { can: ['licenceCanPersonal', 'licenceCanModify', 'licenceCanSell'], cannot: [] },
    conditional: {
      can: ['licenceCanPersonal', 'licenceCanModify', 'licenceCanSellIf'],
      cannot: ['licenceCannotBlind']
    },
    forbidden: {
      can: ['licenceCanPersonal', 'licenceCanModify'],
      cannot: ['licenceCannotSell', 'licenceCannotClient']
    }
  } as const satisfies Record<CommercialUse, { can: MessageKey[]; cannot: MessageKey[] }>;

  let { use }: { use: ResultUse } = $props();

  const id = $props.id();
  let open = $state(false);
  let root: HTMLDivElement;
  let trigger: HTMLButtonElement;

  const VERDICT = {
    allowed: 'commercialAllowed',
    conditional: 'commercialConditional',
    forbidden: 'commercialForbidden'
  } as const satisfies Record<CommercialUse, MessageKey>;

  const licence = $derived(use.licence);
  // On a phone the chip shows only an icon: the verdict stays in its name for assistive tools.
  const verdict = $derived(t(licence ? VERDICT[licence.use] : 'commercialUnknown'));
  const rights = $derived(licence && RIGHTS[licence.use]);
  // Lifting a restriction means replacing every model that imposes it, not only the one named.
  const imposing = $derived(
    licence && licence.use !== 'allowed'
      ? use.models.filter((model) => model.licence.commercial_use === licence.use)
      : []
  );
  const list = $derived(new Intl.ListFormat(language.current, { type: 'disjunction' }));
  // The dates of the registry are calendar days: read in UTC so that no time zone moves them.
  const day = $derived(
    new Intl.DateTimeFormat(language.current, { dateStyle: 'long', timeZone: 'UTC' })
  );
  // What the result asks of the user: the duties of every model that made it, once each.
  const duties = $derived(dutiesOf(use.models.map((model) => model.id)));

  // Any click or focus that lands outside the button and its panel closes the panel: having to
  // click the button again to get rid of it was the complaint.
  function outside(event: MouseEvent | FocusEvent) {
    const target = event instanceof FocusEvent ? event.relatedTarget : event.target;
    if (open && (!(target instanceof Node) || !root.contains(target))) open = false;
  }

  function keyboard(event: KeyboardEvent) {
    if (!open || event.key !== 'Escape') return;
    event.preventDefault();
    open = false;
    trigger.focus();
  }
</script>

<svelte:window onclick={outside} onkeydown={keyboard} />

<div class="lic-pop" bind:this={root} onfocusout={outside}>
  <button
    bind:this={trigger}
    class="lic-chip"
    class:open
    type="button"
    aria-expanded={open}
    aria-controls="{id}-panel"
    aria-label="{verdict}. {t('licenceOpen')}"
    title={t('licenceOpen')}
    onclick={() => (open = !open)}
  >
    {#if licence}
      <LicenceBadge use={licence.use} />
    {:else}
      <LicenceBadge use="conditional" label={t('commercialUnknown')} />
    {/if}
    <span class="lic-caret"><Icon name="chevron" /></span>
  </button>
  {#if open}
    <div id="{id}-panel" class="lic-body" role="region" aria-label={t('licenceTitle')}>
      <div class="lic-verdict {licence?.use ?? 'conditional'}">
        {#if licence}
          <LicenceBadge use={licence.use} />
          {#if licence.use !== 'allowed'}
            <p>
              {t('licenceBecause', {
                model: licence.model.title,
                licence: licence.model.licence.name
              })}
            </p>
          {/if}
        {:else}
          <LicenceBadge use="conditional" label={t('commercialUnknown')} />
        {/if}
        {#if use.unsure}<p>{t('detailsUseUnsure')}</p>{/if}
      </div>

      {#if rights}
        <h4>{t('licenceCan')}</h4>
        <ul class="lic-rights can">
          {#each rights.can as key (key)}<li><Icon name="check" />{t(key)}</li>{/each}
        </ul>
        {#if rights.cannot.length}
          <h4>{t('licenceCannot')}</h4>
          <ul class="lic-rights cannot">
            {#each rights.cannot as key (key)}<li><Icon name="forbidden" />{t(key)}</li>{/each}
          </ul>
        {/if}
      {/if}

      {#if duties.length}
        <h4>{t('licenceDuties')}</h4>
        <ul class="lic-duties">
          {#each duties as key (key)}<li>{t(key)}</li>{/each}
        </ul>
      {:else if licence?.use === 'conditional'}
        <h4>{t('licenceMust')}</h4>
        <p class="lic-note">{t('licenceMustRead')}</p>
      {/if}

      {#if imposing.length}
        <h4>{t('licenceLift')}</h4>
        <ul class="lic-lift">
          {#each imposing as model (model.id)}
            {@const freer = freerModels(model, system.workers)}
            {@const lift = termsOf(model.id)?.lift}
            {#if freer.length}
              <li>
                {t('licenceLiftWith', {
                  model: model.title,
                  models: list.format(freer.map((one) => one.title))
                })}
              </li>
            {/if}
            {#if lift}<li>{t('licenceLiftBy', { model: model.title, route: t(lift) })}</li>{/if}
            {#if !freer.length && !lift}
              <li>{t('licenceLiftNone', { model: model.title })}</li>
            {/if}
          {/each}
        </ul>
      {/if}

      {#if use.models.length}
        <h4>{t('licenceModels')}</h4>
        <ul class="lic-models">
          {#each use.models as model (model.id)}
            {@const terms = termsOf(model.id)}
            <li>
              <div class="lic-model-head">
                <span class="lic-model">
                  <b>{model.title}</b>
                  {#if model.licence.url}
                    <a href={model.licence.url} target="_blank" rel="noopener noreferrer">
                      {model.licence.name}
                    </a>
                  {:else}
                    <small>{model.licence.name}</small>
                  {/if}
                </span>
                <LicenceBadge use={model.licence.commercial_use} compact />
              </div>
              {#if terms}
                <p>{t(terms.rule)}</p>
                {#if terms.sharing}<p class="lic-sharing">{t(terms.sharing)}</p>{/if}
                {#if terms.read}
                  <small class="lic-read">
                    {t('licenceRead', { date: day.format(new Date(terms.read)) })}
                  </small>
                {/if}
              {/if}
            </li>
          {/each}
        </ul>
      {/if}

      <p class="lic-advice">{t('licenceNotAdvice')}</p>
    </div>
  {/if}
</div>
