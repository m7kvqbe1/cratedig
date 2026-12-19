<script lang="ts">
  import { untrack } from "svelte";
  import Button from "../components/Button.svelte";
  import Choice from "../components/Choice.svelte";
  import Window from "../components/Window.svelte";
  import { dated, litCells, sentence } from "../lib/format";
  import { keys, PRIORITY } from "../lib/keys";
  import { updater } from "../lib/pipeline.svelte";
  import { store } from "../lib/store.svelte";
  import {
    estimate,
    FORMATS,
    fits,
    leftOff,
    needs,
    progressLine,
    size,
    usb,
    volumeLine,
  } from "../lib/usb.svelte";

  type Props = { onwrite: () => void };

  const BAR = 32;
  const REFRESH_MS = 5000;

  const { onwrite }: Props = $props();
  const log = $state<{ element: HTMLElement | null }>({ element: null });
  const status = $derived(usb.status);
  const volume = $derived(usb.volume);
  const job = $derived(usb.shown);
  const chosen = $derived(usb.volumes.findIndex((each) => each.path === usb.target));
  const tail = $derived(job ? `${job.log.length} ${job.log.at(-1) ?? ""}` : "");
  const plan = $derived(usb.plan);
  const crates = $derived(Boolean(status?.playlists));
  const guesses = $derived(crates ? (volume?.needed ?? status?.estimates) : undefined);
  const needed = $derived(plan?.bytes_needed ?? guesses?.[usb.format] ?? 0);
  const share = $derived(job?.total ? job.done / job.total : 0);
  const count = new Intl.NumberFormat("en-GB");

  $effect(() => {
    untrack(() => {
      store.pane = "lists";
      void usb.load();
      void updater.boot();
    });
    const timer = setInterval(() => {
      if (!usb.running) {
        void usb.load();
      }
    }, REFRESH_MS);
    return () => clearInterval(timer);
  });

  $effect(() => {
    void tail;
    const element = log.element;
    if (element) {
      element.scrollTop = element.scrollHeight;
    }
  });

  $effect(() =>
    keys.push(
      () => ({
        ArrowDown: () => usb.step(1),
        ArrowUp: () => usb.step(-1),
        r: () => void usb.load(),
        k: () => void usb.start(true),
        w: () => {
          if (usb.ready) {
            onwrite();
          }
        },
        e: () => void usb.eject(),
      }),
      PRIORITY.view,
    ),
  );
</script>

{#snippet overrule()}
  {#if usb.dropping && volume?.usable}
    <p class="hint">Press F5 to write anyway and take them off {volume.name}.</p>
  {/if}
{/snippet}

<div class="usb">
  <Window title="Sticks" foot={usb.volumes.length ? `${usb.volumes.length} plugged in` : ""}>
    <div class="scroll column">
      {#if usb.unreadable}
        <p class="problem">Couldn't look for sticks. Is Crate still running?</p>
      {:else if !status}
        <p class="hint">Looking for sticks…</p>
      {:else if !usb.volumes.length}
        <p class="hint">No sticks plugged in.</p>
      {:else}
        <div
          class="volumes"
          role="listbox"
          tabindex="0"
          aria-label="Sticks"
          aria-activedescendant={chosen >= 0 ? `stick-${chosen}` : undefined}
        >
          {#each usb.volumes as each, index (each.path)}
            <!-- svelte-ignore a11y_click_events_have_key_events -->
            <div
              id="stick-{index}"
              class="volume"
              class:on={index === chosen}
              class:unusable={!each.usable}
              role="option"
              aria-selected={index === chosen}
              aria-disabled={usb.running}
              tabindex="-1"
              onclick={() => usb.choose(each.path)}
            >
              <span class="name">{each.name}</span>
              <span class="facts">{volumeLine(each)}</span>
              {#if each.reason}
                <span class="reason">{each.reason}</span>
              {/if}
            </div>
          {/each}
        </div>
      {/if}
      <p class="hint">
        Plug in a stick formatted as MS-DOS (FAT32), which every Pioneer player reads. Older players like the
        XDJ-700 can't read exFAT, and none read Mac (APFS) sticks. To format one, open Disk Utility, choose
        View › Show All Devices, select the stick itself and erase it as MS-DOS (FAT) with the Master Boot
        Record scheme. Press R to look again.
      </p>
      <p class="hint players">
        Works with <span>CDJ-3000</span>, <span>XDJ-XZ</span>, <span>XDJ-RX3</span> and older. The
        <span>CDJ-3000X</span>, <span>CDJ-1500X</span>, <span>XDJ-AZ</span>, <span>XDJ-AN</span>,
        <span>OPUS-QUAD</span> and <span>OMNIS-DUO</span> need OneLibrary: connect the stick to rekordbox 7.3 or
        later once after writing.
      </p>
      {#if status?.last}
        <p class="hint">
          Last written to {status.last.name} on {dated(status.last.finished)}: {count.format(
            status.last.tracks,
          )} tracks.
        </p>
      {/if}
    </div>
  </Window>

  <Window title={volume ? `Write to ${volume.name}` : "Write"} focused>
    <div class="scroll body">
      <p class="intro">
        Writes your crates, tempo playlists, roles and runs to the stick as a rekordbox library that Pioneer
        CDJ and XDJ players can read, with waveforms for every track, and a beat grid for every track with a
        steady beat once it's been analysed: crate grids in Terminal analyses them all. Music some players
        can't play, like FLAC, is converted on the way.
      </p>
      <div class="label" id="format-label">Sound</div>
      <div class="formats" role="radiogroup" aria-labelledby="format-label">
        {#each FORMATS as format (format.id)}
          <div class="format">
            <Choice
              kind="radio"
              name="usb-format"
              label={format.label}
              checked={usb.format === format.id}
              disabled={usb.running}
              onchange={() => (usb.format = format.id)}
            />
            <span class="about">{format.about}</span>
            <span class="estimate">{guesses ? estimate(guesses[format.id]) : ""}</span>
          </div>
        {/each}
      </div>
      {#if status && !crates && !updater.running}
        <p class="hint">No crates yet. Open Library (Alt+L) and update it first.</p>
      {/if}
      {#if volume}
        {#if crates}
          <p class="space" class:short={!fits(needed, volume)}>
            {needs(needed, Boolean(plan))} · {volume.name} has {size(volume.free)} free
            {#if !fits(needed, volume)}· not enough room{/if}
          </p>
        {/if}
        {#each volume.warnings as warning (warning)}
          <p class="warning">! {warning}</p>
        {/each}
      {/if}
      <div class="buttons">
        <Button label="&Write to stick" primary disabled={!usb.ready} onclick={onwrite} />
        <Button label="Chec&k first" disabled={!usb.ready} onclick={() => void usb.start(true)} />
        <Button label=" Stop " disabled={!usb.running} onclick={() => void usb.stop()} />
        <Button label="&Eject" disabled={!volume || usb.running} onclick={() => void usb.eject()} />
      </div>
      {#if updater.running}
        <p class="hint">Your library is being updated. You can write to a stick once that's done.</p>
      {/if}
      {#if usb.problem}
        <p class="problem" role="alert">{usb.problem}</p>
      {/if}
      {#if job && job.state === "running"}
        <div class="progress" role="status">
          <span class="line">{progressLine(job)}</span>
          {#if job.total}
            <span class="bar" aria-hidden="true">
              <span class="lit">{"■".repeat(litCells(share, BAR))}</span><span class="unlit">
                {"■".repeat(BAR - litCells(share, BAR))}
              </span>
            </span>
          {/if}
          {#if job.current}
            <span class="current">{job.current}</span>
          {/if}
        </div>
      {/if}
      {#if job?.error && job.state === "failed"}
        <p class="problem">{sentence(job.error)}</p>
        {@render overrule()}
      {/if}
      {#if job?.state === "done" && !job.check && job.warnings.length}
        {#if job.left_off && volume}
          <p class="problem">{leftOff(job.left_off)} {volume.name}.</p>
        {/if}
        {#each job.warnings as warning, index (index)}
          <p class="warning">! {warning}</p>
        {/each}
      {/if}
      {#if plan}
        {#each plan.problems as problem (problem)}
          <p class="problem">{sentence(problem)}</p>
        {/each}
        {@render overrule()}
        <div class="label" id="plan-label">
          {plan.problems.length ? "What a write would do once that's fixed" : "What a write does"}
        </div>
        <dl class="plan" aria-labelledby="plan-label">
          <dt>Tracks</dt>
          <dd>
            {count.format(plan.tracks)} in {count.format(plan.playlists)}
            {plan.playlists === 1 ? "playlist" : "playlists"}
          </dd>
          <dt>Copy as they are</dt>
          <dd>{count.format(plan.copy)}</dd>
          <dt>Convert</dt>
          <dd>{count.format(plan.transcode)}</dd>
          <dt>Already on the stick</dt>
          <dd>{count.format(plan.keep)}</dd>
          <dt>Remove from the stick</dt>
          <dd>{count.format(plan.remove)}</dd>
          {#if plan.renamed}
            <dt>Renamed to fit the stick</dt>
            <dd>{count.format(plan.renamed)}</dd>
          {/if}
          {#if plan.backup}
            <dt>Back up the old library</dt>
            <dd>{size(plan.backup)} to your Mac</dd>
          {/if}
          {#if plan.cleared}
            <dt>Clear rekordbox's copy</dt>
            <dd>
              {count.format(plan.cleared)}
              {plan.cleared === 1 ? "file" : "files"}, kept on your Mac
            </dd>
          {/if}
        </dl>
        {#each plan.warnings as warning (warning)}
          <p class="warning">! {warning}</p>
        {/each}
      {/if}
      {#if job?.log.length}
        <div class="label">Output</div>
        <div class="log scroll" role="log" aria-label="Output" tabindex="-1" bind:this={log.element}>
          {#each job.log as line, index (index)}
            <div>{line}</div>
          {/each}
        </div>
      {/if}
      <p class="hint foot">First time? Try a spare stick in the deck before your main one.</p>
    </div>
  </Window>
</div>

<style>
  .usb {
    display: grid;
    grid-template-columns: 46ch minmax(0, 1fr);
    grid-template-rows: minmax(0, 1fr);
    gap: 0 16px;
    padding: 12px 6px 0;
    min-height: 0;
    height: 100%;
  }

  .column {
    flex: 1;
    min-height: 0;
    overflow-y: auto;
  }

  .volumes {
    display: grid;
    margin: 8px 0 16px;
  }

  .volume {
    display: grid;
    padding: 0 1ch 4px;
    cursor: pointer;
  }

  .volume.on {
    background: var(--cyan);
    color: var(--black);
  }

  .volume .name {
    color: var(--white);
  }

  .volume.on .name,
  .volume.on .facts,
  .volume.on .reason {
    color: var(--black);
  }

  .volume .facts {
    color: var(--cyan);
  }

  .volume .reason {
    color: var(--yellow);
  }

  .volume.unusable .name {
    color: var(--lblue);
  }

  .hint {
    color: var(--cyan);
    margin: 0 0 8px;
  }

  .body {
    display: flex;
    flex-direction: column;
  }

  .foot {
    margin-top: auto;
    padding-top: 8px;
  }

  .intro {
    margin: 8px 0 16px;
    max-width: var(--measure);
  }

  .players span {
    white-space: nowrap;
  }

  .label {
    color: var(--yellow);
  }

  .formats {
    display: grid;
    grid-template-columns: 14ch minmax(0, 1fr) auto;
    column-gap: 1ch;
    padding: 0 0 8px 2ch;
  }

  .format {
    display: contents;
  }

  .about {
    color: var(--cyan);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .estimate {
    color: var(--white);
    padding-left: 2ch;
  }

  .space {
    margin: 0 0 8px 2ch;
    color: var(--white);
  }

  .space.short {
    color: var(--yellow);
  }

  .warning {
    color: var(--yellow);
    margin: 0 0 4px 2ch;
  }

  .problem {
    color: var(--yellow);
    margin: 0 0 8px;
  }

  .buttons {
    display: flex;
    gap: 3ch;
    padding: 8px 0 16px;
  }

  .progress {
    display: grid;
    gap: 4px;
    padding: 0 0 12px 2ch;
  }

  .bar {
    white-space: pre;
  }

  .lit {
    color: var(--lcyan);
  }

  .unlit {
    color: var(--lblue);
  }

  .current {
    color: var(--cyan);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .plan {
    display: grid;
    grid-template-columns: 26ch auto;
    margin: 0 0 8px 2ch;
  }

  .plan dt {
    color: var(--cyan);
  }

  .plan dd {
    margin: 0;
    color: var(--white);
  }

  .log {
    flex: 1;
    min-height: 4em;
    overflow-y: auto;
    color: var(--grey);
    background: var(--black);
    padding: 0 1ch;
    margin-top: 4px;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
  }
</style>
