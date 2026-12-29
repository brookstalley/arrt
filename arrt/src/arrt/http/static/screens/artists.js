/* Collection › Artists: everyone the library holds work by, by surname, each with a count.
 *
 * Lidarr's artist index is that app's library (ruling 4, `ia-proposal.md` § Artist), and
 * this is ours. One of them, `#artist/<id>`, is `screens/artist.js`. */

import { thumbnailOf } from "../core/addresses.js";
import { api } from "../core/api.js";
import { absentImage, noPicture } from "../core/badges.js";
import { counted } from "../core/counting.js";
import { lifeDates } from "../core/registry.js";
import { el, emptyState, render } from "../core/render.js";
import { backRow, goWithParams, link } from "../core/router.js";
import { state } from "../core/state.js";
import { menuButton, toolbar } from "../core/toolbar.js";

export async function viewArtists(generation) {
  const listing = await api("/api/artists");
  const count = `${counted(listing.artists.length, "artist")} in your collection`;
  const shown = artistView();
  render(
    generation,
    backRow(),
    // The count where every list page says it: the line of facts beside the
    // name, and the one control over the list at that line's end.
    el("header", { class: "page-head" }, [
      el("h1", { text: "Artists" }),
      ...(listing.artists.length
        ? [
            el("p", { class: "page-facts", text: count }),
            toolbar({
              view: menuButton({
                label: "View",
                options: ARTIST_VIEWS,
                current: shown,
                onChoose: (value) => goWithParams({ view: value === POSTERS ? "" : value }),
              }),
            }),
          ]
        : []),
    ]),
    listing.artists.length
      ? shown === TABLE
        ? artistTable(listing.artists, count)
        : artistPosters(listing.artists, count)
      : emptyState("No artists yet.", "Works you accept bring their artists here.", [
          link({ view: "ask" }, { class: "action", text: "Ask" }),
        ]),
  );
}

/* Collection › Artists' two views, Lidarr's names for them: posters by default,
 * the owner's ruling, and the table it had before. The choice is in
 * the address (`?view=table`), as Works' View is, so a reload and a link
 * land on it; the default is left out of the address. */
const POSTERS = "posters";
const TABLE = "table";
const ARTIST_VIEWS = [
  { value: POSTERS, label: "Posters" },
  { value: TABLE, label: "Table" },
];

function artistView() {
  return state.params.view === TABLE ? TABLE : POSTERS;
}

/* One card per artist, in surname order, pictured by their first accepted
 * work that holds a master image (the server's choice, `held_artists`): no
 * artist has a picture of their own. Every artist the index lists has a work,
 * since it lists only artists with a work in circulation. Uncropped, as every
 * work here is shown. A picture that fails to load (an artist none of whose
 * works has its master yet) says so in its place, leaving the card's words. */
function artistPosters(artists, count) {
  return el("section", { "aria-label": count }, [
    el("ul", { class: "grid artist-posters" }, artists.map(({ artist, held, pictured_artwork_id: pictured }) => {
      const target = { view: "artist", id: artist.artist_id };
      // No pictured work means none of theirs holds a master: the placeholder,
      // and no request for a thumbnail the server would refuse.
      let shown = noPicture();
      if (pictured) {
        shown = el("img", { src: thumbnailOf(pictured), alt: "", loading: "lazy" });
        shown.addEventListener("error", () => shown.replaceWith(absentImage("Its picture could not be loaded just now.")));
      }
      const picture = link(target, { class: "card-image", tabindex: "-1", "aria-hidden": true }, [shown]);
      return el("li", { class: "card", "data-artist": artist.artist_id }, [
        picture,
        el("div", { class: "card-body" }, [
          el("h2", { class: "card-title" }, [link(target, { text: artist.name })]),
          el("p", { class: "card-meta", text: [lifeDates(artist), `${held} ${held === 1 ? "work" : "works"}`].filter(Boolean).join(" · ") }),
        ]),
      ]);
    })),
  ]);
}

function artistTable(artists, count) {
  const rows = artists.map(({ artist, held }) =>
    el("tr", {}, [
      el("td", {}, [link({ view: "artist", id: artist.artist_id }, { class: "row-title", text: artist.name })]),
      el("td", { text: lifeDates(artist) || "—" }),
      el("td", { text: String(held) }),
    ]),
  );
  return el("table", {}, [
    // The table's name for a screen reader; the count is seen once, above.
    el("caption", { class: "visually-hidden", text: count }),
    el("thead", {}, [el("tr", {}, ["Artist", "Life", "Works held"].map((h) => el("th", { scope: "col", text: h })))]),
    el("tbody", {}, rows),
  ]);
}
