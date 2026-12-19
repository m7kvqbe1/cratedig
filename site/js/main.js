import { boot } from "./boot.js";
import { crates } from "./crates.js";
import { mixes } from "./mixes.js";
import { mouse } from "./mouse.js";
import { next } from "./next.js";
import { usb } from "./usb.js";
import { $ } from "./util.js";

const DOCS = "docs/";
const SECTIONS = ["boot", "crates", "mixes", "next", "usb", "get"];
const TABBED = { get: "usb" };
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

async function load(name) {
  const response = await fetch(`data/${name}.json`);
  if (!response.ok) {
    throw new Error(`Couldn't load ${name}: ${response.status}`);
  }
  return response.json();
}

function two(value) {
  return String(value).padStart(2, "0");
}

function clock() {
  const now = new Date();
  const element = $("clock");
  element.dateTime = now.toISOString();
  element.textContent = `${now.getDate()} ${MONTHS[now.getMonth()]} ${two(now.getFullYear() % 100)} ${two(now.getHours())}:${two(now.getMinutes())}`;
}

function spy() {
  const tabs = [...document.querySelectorAll(".bar a")];
  function update() {
    const current =
      SECTIONS.filter((id) => $(id).getBoundingClientRect().top < innerHeight * 0.4).pop() ?? "boot";
    const href = `#${TABBED[current] ?? current}`;
    tabs.forEach((tab) => {
      const on = tab.getAttribute("href") === href;
      tab.classList.toggle("on", on);
      tab.toggleAttribute("aria-current", on);
    });
  }
  addEventListener("scroll", update, { passive: true });
  update();
}

function scroll(id) {
  return () => $(id).scrollIntoView();
}

function keys(resort) {
  const dos = $("dos");
  const actions = {
    F1: scroll("boot"),
    F2: scroll("get"),
    F3: scroll("crates"),
    F4: scroll("mixes"),
    F5: resort,
    F6: scroll("next"),
    F7: scroll("usb"),
    F8: () => location.assign(DOCS),
    F10: () => dos.showModal(),
  };
  addEventListener("keydown", (event) => {
    if (dos.open) {
      event.preventDefault();
      dos.close();
      return;
    }
    const action = actions[event.key];
    if (action && !event.metaKey && !event.ctrlKey && !event.altKey) {
      event.preventDefault();
      action();
    }
  });
  dos.addEventListener("pointerdown", () => dos.close());
  $("k5").addEventListener("click", (event) => {
    event.preventDefault();
    resort();
  });
  $("again").addEventListener("click", resort);
  $("k10").addEventListener("click", (event) => {
    event.preventDefault();
    dos.showModal();
  });
}

function top() {
  if (!location.hash) {
    history.scrollRestoration = "manual";
    scrollTo({ top: 0, behavior: "instant" });
  }
}

function poweredOn() {
  return Promise.all(
    document
      .querySelector(".screen")
      .getAnimations()
      .map((animation) => animation.finished),
  );
}

async function start() {
  top();
  mouse();
  clock();
  setInterval(clock, 10000);
  spy();
  const [library, crateData, mix, seeds] = await Promise.all(
    ["library", "crates", "mix", "next"].map(load),
  ).catch((error) => {
    $("pitch").classList.add("on");
    throw error;
  });
  boot(library);
  await poweredOn();
  keys(crates(crateData, library));
  mixes(mix);
  next(seeds);
  usb(library);
}

start();
