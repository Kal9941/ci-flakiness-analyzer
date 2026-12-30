"use strict";
// It filters and draws. What is flaky, and why, comes decided in the data.
(() => {
  const DATA = JSON.parse(document.getElementById("data").textContent);
  const MAIN = document.getElementById("main");
  const SVG = "http://www.w3.org/2000/svg";
  const DAY = 24 * 60 * 60 * 1000;

  const STRIP = 30;
  const MAP_ROWS = 30;
  const FIRST_ROWS = 12;
  const MORE_ROWS = 50;

  // A result: [place of the run, attempt, letter, seconds, failed tries].
  const [RUN, TRY, STATUS, SECONDS, FAILED_TRIES] = [0, 1, 2, 3, 4];
  // A run: [id, repository, workflow, event, branch, time, [attempt, its start] of each, headline].
  const [ID, REPOSITORY, TIME, STARTS] = [0, 1, 5, 6];

  const STATES = {
    flaky: ["f", "Flaky"],
    maybe: ["m", "Maybe flaky"],
    failed: ["s", "Failed only"],
    slower: ["m", "Getting slower"],
    slow: ["m", "Slow"],
    healthy: ["p", "Healthy"],
  };
  const WORDS = { p: "passed", f: "failed", s: "skipped" };
  const MARKS = { p: "", f: "×", s: "", r: "!" };
  const ICONS = {
    p: "M3 8l3.5 3.5L13 5",
    f: "M4 4l8 8M12 4l-8 8",
    m: "M5.5 6a2.5 2.5 0 1 1 3.4 2.3c-.6.3-.9.7-.9 1.4M8 12.6v.1",
    r: "M8 3v6M8 12.6v.1",
    s: "M4 8h8",
  };

  const isFlaky = (item) => item.state === "flaky" || item.state === "maybe";
  const flaky = (kind) => DATA[kind].items.filter(isFlaky).length;
  const NO_FILTER = { repository: "", workflow: "", report: "", days: 0, show: "", text: "" };
  const view = {
    ...NO_FILTER,
    kind: flaky("jobs") > flaky("tests") || !DATA.tests.items.length ? "jobs" : "tests",
    rows: FIRST_ROWS,
    moreFilters: false,
    pipeline: "",
    pattern: "",
    mapRows: MAP_ROWS,
  };

  // ---- Elements. Text is always a text node: a name can be anything.

  function fill(element, attributes, children) {
    for (const [name, value] of Object.entries(attributes)) {
      if (typeof value === "function") element.addEventListener(name, value);
      else if (value === true) element.setAttribute(name, "");
      else if (value !== false && value != null) element.setAttribute(name, value);
    }
    element.append(...children.flat(Infinity).filter((c) => c != null && c !== false && c !== ""));
    return element;
  }
  const el = (tag, attributes = {}, ...children) =>
    fill(document.createElement(tag), attributes, children);
  const svg = (tag, attributes = {}, ...children) =>
    fill(document.createElementNS(SVG, tag), attributes, children);

  const hidden = (text) => el("span", { class: "hidden" }, text);
  const icon = (letter) =>
    el(
      "span",
      { class: `ic ${letter}`, "aria-hidden": "true" },
      svg(
        "svg",
        {
          viewBox: "0 0 16 16",
          fill: "none",
          stroke: "currentColor",
          "stroke-width": 2.6,
          "stroke-linecap": "round",
          "stroke-linejoin": "round",
        },
        svg("path", { d: ICONS[letter] }),
      ),
    );
  const tag = (letter, text) => el("span", { class: `tag ${letter}` }, icon(letter), text);
  const stateTag = (item) => (item.ran ? tag(...STATES[item.state]) : tag("s", "Never ran"));

  // ---- Words.

  const count = (number, noun) => `${number.toLocaleString("en")} ${noun}${number === 1 ? "" : "s"}`;
  const kindName = (kind) => (kind === "jobs" ? "Jobs" : "Tests");
  const noun = () => view.kind.slice(0, -1);
  const date = (time) =>
    new Date(time).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });
  // When the attempt started: it can be days after the run.
  const STARTED = DATA.runs.map((run) => new Map(run[STARTS]));
  const runTime = ([place, attempt]) =>
    Date.parse(STARTED[place].get(attempt) ?? DATA.runs[place][TIME]);
  const word = (result) =>
    result[STATUS] === "r" ? `passed after ${tries(result[FAILED_TRIES])}` : WORDS[result[STATUS]];
  const tries = (number) => `${number} failed ${number === 1 ? "try" : "tries"}`;
  const about = (result) => `${date(runTime(result))}, try ${result[TRY]}: ${word(result)}`;

  // The owner says nothing when all the repositories have the same one.
  const OWNERS = new Set(DATA.runs.map((run) => run[REPOSITORY].split("/")[0]));
  const short = (repository) => (OWNERS.size === 1 ? repository.split("/").pop() : repository);
  const source = (item) =>
    [short(item.repository), item.workflow, item.report].filter(Boolean).join(" · ");
  const pipelineName = (pipeline) => `${pipeline.repository} · ${pipeline.workflow}`;

  // ---- Filters.

  const NEWEST = DATA.runs
    .flatMap((run) => [run[TIME], ...run[STARTS].map(([, start]) => start)])
    .reduce((newest, time) => Math.max(newest, Date.parse(time)), 0);
  const inPeriod = (item) =>
    view.days
      ? item.results.filter((result) => NEWEST - runTime(result) < view.days * DAY)
      : item.results;
  const failures = (results) => results.filter((result) => result[STATUS] === "f").length;

  function shown(item) {
    const results = inPeriod(item);
    const wanted = {
      "": () => true,
      flaky: () => isFlaky(item),
      failed: () => failures(results) > 0,
      slow: () => "median" in item,
    }[view.show];
    return (
      results.length > 0 &&
      (!view.repository || item.repository === view.repository) &&
      (!view.workflow || item.workflow === view.workflow) &&
      (!view.report || item.report === view.report) &&
      `${item.name} ${source(item)}`.toLowerCase().includes(view.text.trim().toLowerCase()) &&
      wanted()
    );
  }

  // ---- Parts.

  function kindButtons() {
    const button = (kind) =>
      el(
        "button",
        {
          id: `kind-${kind}`,
          type: "button",
          "aria-pressed": String(view.kind === kind),
          click: () => {
            Object.assign(view, NO_FILTER, { kind, rows: FIRST_ROWS });
            Object.assign(view, { pattern: "", mapRows: MAP_ROWS });
            redraw();
          },
        },
        kindName(kind),
      );
    return el(
      "div",
      { class: "pills kinds", role: "group", "aria-label": "What to look at" },
      ["jobs", "tests"].map(button),
    );
  }

  function strip(item) {
    const results = inPeriod(item);
    const last = results.slice(-STRIP);
    const older = failures(results.slice(0, -STRIP));
    const label = [
      `Last ${count(last.length, "result")}: ${failures(last)} failed`,
      older && count(older, "older failure"),
    ];
    return el(
      "div",
      {},
      el(
        "div",
        { class: "strip", role: "img", "aria-label": label.filter(Boolean).join(", ") },
        Array.from({ length: STRIP - last.length }, () => el("i", { class: "n" })),
        last.map((r) => el("i", { class: r[STATUS], title: about(r) }, MARKS[r[STATUS]])),
      ),
      older > 0 && el("span", { class: "old" }, `+ ${count(older, "older failure")}`),
    );
  }

  const LEGEND = [
    ["p", "passed"],
    ["f", "failed"],
    ["r", "passed after a failed try"],
    ["s", "skipped"],
  ];
  const legend = (note, entries = LEGEND) =>
    el(
      "p",
      { class: "legend" },
      entries.map(([letter, text]) =>
        el("span", {}, el("i", { class: letter, "aria-hidden": "true" }, MARKS[letter]), text),
      ),
      el("span", { class: "mute" }, note),
    );

  // A column: {height: from 0 to 1 or null, label: what is seen, text: what it means}.
  const columns = (id, found) =>
    el(
      "ol",
      { class: "bars", id },
      found.map(({ height, label, text, letter }) =>
        el(
          "li",
          { title: text },
          hidden(text),
          el("span", { class: "label", "aria-hidden": "true" }, label),
          el("i", {
            class: height === null ? "no" : letter || "p",
            style: height === null ? null : `height:${Math.max(3, Math.round(92 * height))}px`,
          }),
        ),
      ),
    );

  function weeklyColumns(id, values, words) {
    const largest = Math.max(...values.map((value) => value ?? 0)) || 1;
    const week = (place) => date(`${DATA.weeks[place]}T00:00Z`);
    const label = (value) => (value === null ? "–" : value && value < 0.05 ? "<0.1" : tidy(value));
    return [
      columns(
        id,
        values.map((value, place) => ({
          height: value === null ? null : value / largest,
          label: label(value),
          text: `Week of ${week(place)}: ${words[place]}`,
        })),
      ),
      el(
        "div",
        { class: "ends mute", "aria-hidden": "true" },
        el("span", {}, `Week of ${week(0)}`),
        el("span", {}, week(values.length - 1)),
      ),
      values.includes(null) && el("p", { class: "mute" }, "– is a week with too little data."),
    ];
  }
  const tidy = (value) => String(Number(value.toFixed(value < 10 ? 1 : 0)));

  function select(id, label, options, value, change) {
    return el(
      "label",
      {},
      label,
      el(
        "select",
        {
          id,
          change: (event) => {
            change(event.target.value);
            redraw(id);
          },
        },
        options.map(([key, text]) =>
          el("option", { value: key, selected: key === String(value) }, text),
        ),
      ),
    );
  }

  const notice = (title, ...children) =>
    el("section", { class: "card hero one" }, el("div", {}, el("h1", {}, title), children));

  const noRun = () => [
    notice(
      "No run collected yet",
      el("p", { class: "lead" }, "This page shows the history of GitHub Actions. Collect it first:"),
      el("pre", {}, "flakiness collect --config flakiness.toml --db flakiness.db"),
    ),
  ];
  const nothingOfThisKind = () =>
    view.kind === "tests"
      ? notice(
          "No test report yet",
          el("p", { class: "lead" }, "The runs left no test report, so only the jobs are known."),
        )
      : notice(
          "No job to compare",
          el("p", { class: "lead" }, "No job was collected, or the configuration ignores all."),
        );

  // ---- Home.

  function home() {
    if (!DATA.history.runs) return noRun();
    const { items } = DATA[view.kind];
    if (!items.length) return [kindButtons(), nothingOfThisKind()];
    const first = items.slice(0, 3).filter((item) => item.state !== "healthy");
    return [
      kindButtons(),
      conclusion(items),
      first.length > 0 &&
        el(
          "section",
          { id: "start" },
          el("h2", {}, "Start here"),
          el("div", { class: "three" }, first.map(card)),
        ),
      el("h2", {}, `All ${view.kind}`),
      tools(items),
      el("div", { id: "list" }, list()),
      legend("Last 30 results, the newest on the right."),
      el("h2", {}, "Week by week"),
      el("div", { class: "two" }, failureRates(), durations()),
    ];
  }

  function conclusion(items) {
    const states = (...names) => items.filter((item) => names.includes(item.state)).length;
    const [sure, maybe, failed] = [states("flaky"), states("maybe"), states("failed")];
    const need = sure + maybe;
    const calm = items.length - need - failed;
    const also = failed
      ? `${need ? "Another " : ""}${count(failed, noun())} failed, but nothing shows flakiness there.`
      : "";
    const lead = need
      ? `${need === 1 ? "It" : "They"} failed and passed on the same code. ${also}`
      : also || "Every result agrees with the others on the same code.";
    return el(
      "section",
      { class: "card hero", id: "summary" },
      el(
        "div",
        {},
        el(
          "h1",
          {},
          need
            ? `${count(need, noun())} ${need === 1 ? "needs" : "need"} a look`
            : "All calm. Nothing flaky here",
        ),
        el("p", { class: "lead" }, lead),
        el(
          "div",
          { class: "keys" },
          tag("f", `${sure} flaky`),
          tag("m", `${maybe} maybe flaky`),
          tag("s", `${failed} failed only`),
          view.kind === "tests" && states("slower") > 0 && tag("m", `${states("slower")} getting slower`),
        ),
      ),
      ring(calm, items.length),
    );
  }

  function ring(calm, total) {
    const round = 2 * Math.PI * 42;
    const circle = (color, width, length) =>
      svg("circle", {
        cx: 50,
        cy: 50,
        r: 42,
        fill: "none",
        stroke: `var(--${color})`,
        "stroke-width": width,
        "stroke-dasharray": `${length} ${round}`,
      });
    const part = (calm / total) * round;
    // A thin gap tells the two parts apart without the color.
    const gap = calm && calm < total ? 3 : 0;
    return el(
      "div",
      {
        class: "ring",
        id: "ring",
        role: "img",
        "aria-label": `${calm} of ${total} never failed`,
      },
      svg(
        "svg",
        { viewBox: "0 0 100 100" },
        circle("bad", 11, round),
        gap > 0 && circle("card", 13, Math.min(round, part + gap)),
        calm > 0 && circle("ok", 11, Math.max(1, part - gap)),
      ),
      el(
        "div",
        {},
        el("b", {}, calm.toLocaleString("en")),
        el("span", { class: "mute" }, `of ${total.toLocaleString("en")}`),
        el("span", { class: "mute" }, "never failed"),
      ),
    );
  }

  const card = (item) =>
    el(
      "a",
      { class: "card pick", href: address(item) },
      el("div", {}, stateTag(item)),
      el("div", {}, el("h3", {}, item.name), el("div", { class: "mute" }, source(item))),
      strip(item),
      el("p", {}, item.reason),
      el("span", { class: "go" }, "See why →"),
    );
  const address = (item, kind = view.kind) => `#${kind.slice(0, -1)}-${item.key}`;

  function tools(items) {
    const of = (field, from = items) =>
      [["", "All"]].concat(
        [...new Set(from.map((item) => item[field]))].sort().map((value) => [value, value]),
      );
    const here = items.filter((item) => !view.repository || item.repository === view.repository);
    const set = (changes) => {
      Object.assign(view, changes, { rows: FIRST_ROWS });
    };
    const chips = [
      ["", "Everything"],
      ["flaky", "Flaky"],
      ["failed", "Failed"],
      ...(view.kind === "tests" ? [["slow", "Slow"]] : []),
    ];
    const periods = [
      ["0", "All time"],
      ["7", "Last 7 days"],
      ["30", "Last 30 days"],
    ];
    return el(
      "div",
      { class: "tools" },
      el("input", {
        id: "text",
        class: "search",
        type: "search",
        "aria-label": `Search ${view.kind}`,
        placeholder: `Search ${view.kind}`,
        value: view.text,
        input: (event) => {
          Object.assign(view, { text: event.target.value, rows: FIRST_ROWS });
          document.getElementById("list").replaceChildren(...list());
        },
      }),
      el(
        "div",
        { class: "chips", id: "show", role: "group", "aria-label": "Show" },
        chips.map(([value, text]) =>
          el(
            "button",
            {
              id: `show-${value || "all"}`,
              class: "chip",
              type: "button",
              "aria-pressed": String(view.show === value),
              click: () => {
                set({ show: value });
                redraw();
              },
            },
            text,
          ),
        ),
      ),
      el(
        "details",
        { class: "more", id: "more-filters", open: view.moreFilters },
        el("summary", {}, "More filters"),
        el(
          "div",
          { class: "sel" },
          select("repository", "Repository", of("repository"), view.repository, (value) =>
            set({ repository: value, workflow: "", report: "" }),
          ),
          select("workflow", "Workflow", of("workflow", here), view.workflow, (value) =>
            set({ workflow: value }),
          ),
          view.kind === "tests" &&
            select("report", "Report or browser", of("report", here), view.report, (value) =>
              set({ report: value }),
            ),
          select("days", "Period", periods, view.days, (value) => set({ days: Number(value) })),
        ),
      ),
      el(
        "p",
        { class: "mute", role: "status" },
        view.days > 0 &&
          `Only results of the ${view.days} days before the newest run are drawn. ` +
            "States and reasons use the whole history.",
      ),
    );
  }

  function list() {
    const items = DATA[view.kind].items.filter(shown);
    if (!items.length) {
      const clear = () => {
        Object.assign(view, NO_FILTER);
        redraw("text");
      };
      return [
        el(
          "div",
          { class: "card" },
          el("h3", {}, "Nothing here"),
          el("p", { class: "mute" }, "No result matches your filters."),
          el("button", { class: "btn", type: "button", click: clear }, "Clear filters"),
        ),
      ];
    }
    const left = items.length - view.rows;
    const more = () => {
      const next = view.rows;
      view.rows += MORE_ROWS;
      document.getElementById("list").replaceChildren(...list());
      document.querySelectorAll("#list .row")[next].focus();
    };
    return [
      el("div", { class: "card list" }, items.slice(0, view.rows).map(row)),
      ...(left > 0
        ? [
            el(
              "p",
              { class: "after" },
              el(
                "button",
                { class: "btn", type: "button", click: more },
                `Show ${Math.min(left, MORE_ROWS)} more`,
              ),
              el("span", { class: "mute" }, `${view.rows} of ${items.length.toLocaleString("en")}`),
            ),
          ]
        : []),
    ];
  }

  const row = (item) =>
    el(
      "a",
      { class: "row", href: address(item) },
      el(
        "div",
        {},
        el("b", { class: "name" }, item.name),
        el("div", { class: "mute" }, source(item)),
      ),
      strip(item),
      el("div", {}, stateTag(item)),
    );

  function failureRates() {
    const { weeks } = DATA[view.kind];
    const values = weeks.map(([, , value]) => (value === null ? null : 100 * value));
    const words = weeks.map(([failed, ran, , rate]) => (ran ? `${rate} (${failed} of ${ran})` : rate));
    return el(
      "section",
      { class: "card" },
      el("h3", {}, `How often ${view.kind} fail (%)`),
      weeks.length > 0 && weeklyColumns("rates", values, words),
      el("p", { class: "mute" }, "All repositories together."),
    );
  }

  function durations() {
    const found = DATA.pipelines.find((pipeline) => pipelineName(pipeline) === view.pipeline);
    const options = [
      ["", "Choose a pipeline"],
      ...DATA.pipelines.map(pipelineName).map((name) => [name, name]),
    ];
    const words = found?.minutes.map((m) => (m === null ? "No data" : `${tidy(m)} min`));
    return el(
      "section",
      { class: "card" },
      el("h3", {}, "How long the pipeline takes (min)"),
      el("p", { class: "mute" }, "The median of the tries that passed. Each pipeline has its own pace."),
      select("pipeline", "Pipeline", options, view.pipeline, (value) => {
        view.pipeline = value;
      }),
      found && weeklyColumns("durations", found.minutes, words),
    );
  }

  // ---- A test or a job.

  const BY_KEY = {
    test: new Map(DATA.tests.items.map((item) => [item.key, item])),
    job: new Map(DATA.jobs.items.map((item) => [item.key, item])),
  };
  const PLACES = new Map(DATA.runs.map((run, place) => [String(run[ID]), place]));

  const runAddress = (place) => `#run-${DATA.runs[place][ID]}`;
  const back = () => el("a", { class: "back", href: "#overview" }, "← Home");
  const bubble = (result, before = "") =>
    el(
      "span",
      { class: `bub ${result[STATUS]}` },
      icon(result[STATUS]),
      el("span", {}, before, el("span", { class: "w" }, word(result))),
    );
  const seconds = (value) => `${Number(value.toFixed(value < 10 ? 2 : 0))} s`;

  function detail(kind, item) {
    return [
      back(),
      el(
        "section",
        { class: "card hero one" },
        el(
          "div",
          {},
          stateTag(item),
          el("h1", { class: "long" }, item.name),
          el("p", { class: "mute" }, source(item)),
          el("p", { class: "lead" }, item.reason),
          facts(item),
        ),
      ),
      evidence(item),
      el("h2", {}, "Every result"),
      el(
        "div",
        { class: "card" },
        el(
          "div",
          { class: "all", id: "results" },
          item.results.map((r) =>
            el(
              "a",
              {
                class: r[STATUS],
                href: runAddress(r[RUN]),
                title: about(r),
                "aria-label": about(r),
              },
              MARKS[r[STATUS]],
            ),
          ),
        ),
        legend("The oldest first. Pick one to open its run."),
      ),
      messages(item),
      el("div", { class: "two after" }, times(item), kind === "job" ? log(item) : siblings(item)),
    ];
  }

  function facts(item) {
    const fact = (value, text) => el("div", {}, el("b", {}, value), el("span", { class: "mute" }, text));
    const skipped = item.results.length - item.ran;
    return el(
      "div",
      { class: "facts", id: "facts" },
      fact(item.rate, `failure rate: ${item.failed} of ${item.ran}`),
      fact(item.ran.toLocaleString("en"), skipped ? `results, and ${skipped} skipped` : "results"),
      "median" in item && fact(`${item.median.toFixed(2)} s`, "usual time now"),
    );
  }

  function evidence({ results, retried, same }) {
    if (!retried.runs.length && !same.pairs.length) return null;
    const more = (number) => number > 0 && el("p", { class: "mute" }, `and ${number} more`);
    const open = (place, text) => el("a", { class: "btn", href: runAddress(place) }, text);
    const arrow = (sign) => el("span", { class: "arrow", "aria-hidden": "true" }, sign);
    return el(
      "section",
      { id: "evidence" },
      el("h2", {}, "Same code, different results"),
      el(
        "div",
        { class: "card" },
        retried.runs.map((place) =>
          el(
            "div",
            { class: "try" },
            results
              .filter((r) => r[RUN] === place)
              .map((r, n) => [n > 0 && arrow("→"), bubble(r, `Try ${r[TRY]} `)]),
            open(place, `Run of ${date(DATA.runs[place][TIME])}`),
          ),
        ),
        more(retried.more),
        same.pairs.map(([failed, passed]) =>
          el(
            "div",
            { class: "try" },
            el("span", { class: "bub f" }, icon("f"), "One run failed"),
            arrow("≠"),
            el("span", { class: "bub p" }, icon("p"), "Another passed"),
            open(failed, "Failed run"),
            open(passed, "Passed run"),
          ),
        ),
        more(same.more),
      ),
    );
  }

  function messages(item) {
    if (!item.messages.length) return null;
    return el(
      "section",
      { id: "messages" },
      el("h2", {}, "What it said when it failed"),
      item.messages.map((group) =>
        el(
          "div",
          { class: "card" },
          el(
            "h3",
            {},
            group.count === 1 ? "Once, on " : `${group.count} times, last on `,
            el("a", { href: runAddress(group.run) }, date(runTime([group.run, group.attempt]))),
          ),
          el("pre", { tabindex: 0 }, group.text),
        ),
      ),
    );
  }

  function times(item) {
    const known = item.results.map((r) => r[SECONDS]).filter((value) => value !== null);
    const longest = Math.max(0, ...known);
    return el(
      "section",
      { class: "card" },
      el("h3", {}, "How long it takes"),
      known.length > 0
        ? [
            columns(
              "seconds",
              item.results.map((r) => ({
                height: r[SECONDS] === null ? null : longest && r[SECONDS] / longest,
                letter: r[STATUS],
                text: `${about(r)}, ${r[SECONDS] === null ? "time unknown" : seconds(r[SECONDS])}`,
              })),
            ),
            el("p", { class: "mute" }, `Longest: ${seconds(longest)}. The oldest first.`),
          ]
        : el("p", { class: "mute" }, "The report does not say."),
    );
  }

  const log = (item) =>
    el(
      "section",
      { class: "card" },
      el("h3", {}, "Why it failed"),
      el(
        "p",
        { class: "mute" },
        item.failed
          ? "Its log is on GitHub. Open a failed run above, and compare it with a try that passed."
          : "It never failed.",
      ),
    );

  function siblings(item) {
    if (!item.siblings.length) return null;
    const others = item.siblings.map(([key, name]) => [BY_KEY.test.get(key), name]);
    const letter = (other) => (other.ran ? STATES[other.state][0] : "s");
    const words = (other) => {
      if (!other.ran) return "never ran";
      if (other.failed) return `failed ${other.failed} of ${other.ran}`;
      return isFlaky(other) ? "passed only after failed tries" : `never failed in ${other.ran}`;
    };
    return el(
      "section",
      { class: "card", id: "siblings" },
      el("h3", {}, "The same test elsewhere"),
      others.map(([other, name]) =>
        el(
          "div",
          { class: "try" },
          icon(letter(other)),
          el("a", { href: address(other, "tests") }, name),
          el("span", { class: "mute" }, words(other)),
        ),
      ),
    );
  }

  // ---- A run.

  function run(place) {
    const [id, repository, workflow, event, branch, time, starts, ending] = DATA.runs[place];
    const here = (kind) =>
      DATA[kind].items
        .map((item) => ({ item, results: item.results.filter((r) => r[RUN] === place) }))
        .filter(({ results }) => results.length);
    const [jobs, tests] = [here("jobs"), here("tests")];
    const numbers = [...jobs, ...tests].flatMap(({ results }) => results.map((r) => r[TRY]));
    const attempts = [...new Set([...numbers, ...starts.map(([number]) => number)])].sort((a, b) => a - b);
    const github = `https://github.com/${repository}/actions/runs/${id}`;
    const restless = tests.filter(({ results }) => results.some((r) => "fr".includes(r[STATUS])));
    return [
      back(),
      el(
        "section",
        { class: "card hero" },
        el(
          "div",
          {},
          el("h1", {}, ending),
          el("p", { class: "lead" }, `${short(repository)} · ${workflow}`),
          el(
            "p",
            { class: "mute" },
            `${fullDate(time)} · ${event.replaceAll("_", " ")} on ${branch} · run ${id}`,
          ),
        ),
        outside(github, "btn main", "Open on GitHub"),
      ),
      jobs.length > 0 && el("h2", {}, "Jobs, try by try"),
      jobs.length > 0 && attemptsTable("jobs", "Job", jobs, attempts, github),
      el("h2", {}, "Tests"),
      restless.length > 0 && attemptsTable("tests", "Test that failed", restless, attempts, github),
      totals(tests, attempts),
    ];
  }

  const outside = (href, name, ...text) =>
    el("a", { class: name, href, target: "_blank", rel: "noreferrer" }, text);
  const fullDate = (time) => {
    const day = { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" };
    return `${new Date(time).toLocaleDateString("en-GB", day)}, ${time.slice(11, 16)} UTC`;
  };
  const failed = (results) => results.some((r) => r[STATUS] === "f");
  const changed = (results) => failed(results) && results.some((r) => "pr".includes(r[STATUS]));

  function attemptsTable(id, title, found, attempts, github) {
    // A test can also be missing because its report is.
    const missing = id === "jobs" ? "not repeated" : "no result";
    const order = ({ results }) => (changed(results) ? 0 : failed(results) ? 1 : 2);
    const sorted = found.map((one, n) => [order(one), n, one]).sort((a, b) => a[0] - b[0] || a[1] - b[1]);
    return el(
      "div",
      { class: "card scroll", tabindex: 0, role: "region", "aria-label": `${title}, try by try` },
      el(
        "table",
        { id },
        el(
          "thead",
          {},
          el(
            "tr",
            {},
            el("th", { scope: "col" }, title),
            attempts.map((n) =>
              el(
                "th",
                { scope: "col" },
                outside(`${github}/attempts/${n}`, null, `Try ${n}`, hidden(" on GitHub")),
              ),
            ),
          ),
        ),
        el(
          "tbody",
          {},
          sorted.map(([, , { item, results }]) =>
            el(
              "tr",
              { class: changed(results) && "ch" },
              el(
                "td",
                {},
                el("a", { href: address(item, id) }, el("b", {}, item.name)),
                changed(results) && el("div", { class: "mute" }, "changed its mind"),
              ),
              attempts.map((n) => {
                const result = results.find((r) => r[TRY] === n);
                return el(
                  "td",
                  {},
                  result ? bubble(result) : el("span", { class: "mute" }, missing),
                );
              }),
            ),
          ),
        ),
      ),
    );
  }

  function totals(tests, attempts) {
    const number = (n, letters) =>
      tests.filter(({ results }) =>
        results.some((r) => r[TRY] === n && letters.includes(r[STATUS])),
      ).length;
    const line = (n) => {
      const [passed, bad, skipped] = [number(n, "pr"), number(n, "f"), number(n, "s")];
      if (!passed && !bad && !skipped) return null;
      return el(
        "div",
        { class: "try" },
        el("b", {}, `Try ${n}`),
        tag("p", `${passed} passed`),
        bad > 0 && tag("f", `${bad} failed`),
        skipped > 0 && tag("s", `${skipped} skipped`),
      );
    };
    return el(
      "div",
      { class: "card after", id: "totals" },
      tests.length
        ? attempts.map(line)
        : el("p", {}, "This run left no test report, so only its jobs are known."),
    );
  }

  // ---- Patterns: a row is a test or a job, a column is a try.

  function patterns() {
    if (!DATA.history.runs) return noRun();
    const found = DATA[view.kind].patterns;
    if (!found.length) return [kindButtons(), nothingOfThisKind()];
    const pattern = found.find((one) => pipelineName(one) === view.pattern) || found[0];
    const options = found.map(pipelineName).sort().map((name) => [name, name]);
    const note = (title, text) =>
      el("div", { class: "card" }, el("h3", {}, title), el("p", { class: "mute" }, text));
    return [
      kindButtons(),
      el(
        "section",
        { class: "card hero one" },
        el(
          "div",
          {},
          el("h1", {}, pattern.headline),
          el("p", { class: "lead" }, pattern.advice),
          select("pattern", "Pipeline", options, pipelineName(pattern), (value) =>
            Object.assign(view, { pattern: value, mapRows: MAP_ROWS }),
          ),
        ),
      ),
      el("h2", {}, pattern.tries.length === 1 ? "The last try" : `The last ${pattern.tries.length} tries`),
      map(pattern),
      el(
        "div",
        { class: "two after" },
        note("A row with many ×", `That ${noun()} is a suspect. Look at it first.`),
        note(
          "A column with many ×",
          "They broke together: suspect the environment, or a real defect.",
        ),
      ),
    ];
  }

  function map(pattern) {
    const name = ([place, attempt]) => `${place}.${attempt}`;
    const wanted = new Set(pattern.tries.map(name));
    const rows = DATA[view.kind].items
      .filter((i) => i.repository === pattern.repository && i.workflow === pattern.workflow)
      .map((item) => {
        const results = item.results.filter((r) => wanted.has(name(r)));
        return { item, bad: failures(results), by: new Map(results.map((r) => [name(r), r])) };
      })
      .filter(({ by }) => by.size)
      .sort((a, b) => b.bad - a.bad);
    const many = (column) => pattern.many[column] && "many";
    const top = (one, column) => {
      const number = pattern.failures[column];
      const text = `${about([...one, "f"]).replace(/failed$/, "")}${number || "none"} failed`;
      return el(
        "td",
        { class: many(column) },
        el("span", { class: "c", "aria-hidden": "true" }, number ? String(number) : ""),
        hidden(many(column) ? `${text}, many together` : text),
      );
    };
    const cell = (result, column) => {
      const letter = result ? result[STATUS] : "n";
      const text = result ? about(result) : "did not run";
      return el(
        "td",
        { class: many(column) },
        letter === "f"
          ? el("a", { class: "f", href: runAddress(result[RUN]), title: text }, "×", hidden(text))
          : el("span", { class: letter, title: text }, MARKS[letter], hidden(text)),
      );
    };
    const left = rows.length - view.mapRows;
    const more = () => {
      const next = view.mapRows;
      view.mapRows += MORE_ROWS;
      draw();
      document.querySelectorAll("#map tbody th a")[next].focus();
    };
    return el(
      "div",
      { class: "card" },
      el(
        "div",
        { class: "scroll", id: "map-box", tabindex: 0, role: "region", "aria-label": "Results by try" },
        el(
          "table",
          { class: "map", id: "map" },
          el(
            "thead",
            {},
            el("tr", {}, el("th", { scope: "row" }, "Failures in the try"), pattern.tries.map(top)),
          ),
          el(
            "tbody",
            {},
            rows
              .slice(0, view.mapRows)
              .map(({ item, by }) =>
                el(
                  "tr",
                  {},
                  el("th", { scope: "row" }, el("a", { href: address(item) }, item.name)),
                  pattern.tries.map((one, column) => cell(by.get(name(one)), column)),
                ),
              ),
          ),
        ),
      ),
      left > 0 &&
        el(
          "p",
          { class: "after" },
          el(
            "button",
            { class: "btn", type: "button", click: more },
            `Show ${Math.min(left, MORE_ROWS)} more`,
          ),
          el("span", { class: "mute" }, `${view.mapRows} of ${rows.length.toLocaleString("en")}`),
        ),
      legend("The newest on the right.", [...LEGEND, ["n", "did not run"]]),
    );
  }

  // ---- Addresses.

  const lost = () => [
    notice(
      "We could not find that",
      el("p", { class: "lead" }, "The history may have changed since the link was made."),
      el("a", { class: "btn main", href: "#overview" }, "Go home"),
    ),
  ];

  function screen() {
    const name = location.hash.slice(1) || "overview";
    if (name === "overview") return home();
    if (name === "patterns") return patterns();
    const [, kind, key] = name.match(/^(test|job|run)-([0-9a-f]+)$/) || [];
    if (kind === "run" && PLACES.has(key)) return run(PLACES.get(key));
    if (BY_KEY[kind]?.has(key)) return detail(kind, BY_KEY[kind].get(key));
    return lost();
  }

  function draw() {
    const box = document.getElementById("map-box");
    const fromEnd = box && box.scrollWidth - box.scrollLeft;
    view.moreFilters = document.getElementById("more-filters")?.open ?? view.moreFilters;
    MAIN.replaceChildren(...screen().filter(Boolean));
    document.title = `${MAIN.querySelector("h1").textContent} · CI Flakiness`;
    const map = document.getElementById("map-box");
    if (map) map.scrollLeft = map.scrollWidth - (view.mapRows > MAP_ROWS && fromEnd ? fromEnd : 0);
    const here = location.hash || "#overview";
    for (const link of document.querySelectorAll("nav a")) {
      if (link.hash === here) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    }
  }

  // The same screen with another choice: the focus stays where it was.
  function redraw(id = document.activeElement?.id) {
    draw();
    if (id) document.getElementById(id)?.focus({ preventScroll: true });
  }

  // "Back" returns to the same place of the list.
  history.scrollRestoration = "manual";
  addEventListener("click", (event) => {
    if (event.target.closest('a[href^="#"]')) history.replaceState({ top: scrollY }, "");
  });
  addEventListener("hashchange", () => {
    draw();
    scrollTo(0, history.state?.top ?? 0);
    MAIN.focus({ preventScroll: true });
  });
  draw();
})();
