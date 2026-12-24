---
artifact: experience-vision
version: 1
depends_on:
  - artifact: product-brief
  - artifact: user-scenarios
last_validated: 2026-12-23
---

# What Arrt is for

*Written 2026-12-23 by the builder, on the owner's brief that day: "make this app awesome for people who love art.
Discovery, collection, presentation. Take chances!" (`owner-rulings.md`). The wording and the choices are the
builder's, and the owner can veto any of them. `product-brief.md` says what the product does,
`information-architecture.md` where each thing is. This page says what it should be like, and it is the first one to
read before designing a screen.*

## In one paragraph

**Arrt is a small museum that belongs to you.** You are its collector, its curator and its most frequent visitor. It
finds pictures you did not know to ask for, keeps the ones you love at a size worth looking at, and hangs them where you
live, properly matted and labelled. You open it for the reason you walk into a museum on a free afternoon: to see
something. Whatever you came for, you leave having looked at a picture.

## Who it is for

Someone who loves art and has a wall. They may know a great deal or very little, and they are curious in bursts: ten
minutes with coffee, an hour on a wet Sunday. They also happen to run the server, but that is a different hat, worn
rarely. **The two hats get two halves of the app.** The front of the house is for the person who loves art. The
machinery is for the person who keeps it running, and it stays behind one door, called *Manage*.

The rest of the household never opens the app. They get the wall, and it has to be good enough that a guest asks.

## What they want, in their words

In rough order of how much it matters. The first five are the product; an app that did only those would be loved.

| | They say | So the app |
|---|---|---|
| 1 | "Show me something." | opens on a picture, different each day, before anyone types or decides anything |
| 2 | "What *is* that?" | answers in a label: who, what, when, and one thing worth knowing |
| 3 | "What else is like it?" | makes every picture a way to other pictures, and says what connects them |
| 4 | "I want that one." | keeps it in one act, and has it ready for the wall without another thought |
| 5 | "Put it up." | hangs it in one act, on the wall they mean |
| 6 | "Let me look properly." | fills the screen, goes right into the paint, and gets out of the way |
| 7 | "I'd forgotten I had that." | brings back what has not been seen for a while |
| 8 | "These belong together." | lets a few pictures become a show with a name and a reason |
| 9 | "How big is it really?" | shows works at their true sizes, beside each other and beside a person |
| 10 | "It knows what I like." | learns from what they keep and say, shows what it learned, and still surprises them |

The evidence for these, and how strong it is, is in § Evidence.

## Three things to do

**Discover: wander, don't search.** Search is for when you know the name. The rest of the time a picture is the
question, and the answer is more pictures. One picture leads to another by the same hand, from the same years, of the
same thing, in the same colours, and now and then to something else entirely. Ask is there for when you would rather say
it in words. Looking is always free.

**Collect: a collection, not a file list.** It can be seen the ways a collector sees one: hung close together, along the
years, at true scale, by colour. Each work has a page that is mostly the work, and it remembers its life with you: when
it came, when it last hung, what you wrote about it.

**Present: hang a show.** A theme has a title, a few words on the wall and an order. It can be walked through full screen
on a tablet, or hung in the living room. A wall in the app looks like the wall in the room.

## The rules this makes

These bind every screen in the front of the house. Each is worded so that a reviewer can look at a screen and say yes
or no.

1. **Pictures first.** The first screenful is mostly art, never a form, a table or an explanation. A page that has no
   picture to show yet says what will be there and offers a way to get one.
2. **Every picture is a door.** Wherever a picture appears it opens, and what it opens leads to at least one more
   picture. No page of art is a dead end.
3. **Say why.** Anything Arrt chose says why in a few plain words that are true: "Also from 1931", "You kept two
   Delaunays". If the reason cannot be said, the picture is not offered.
4. **One act.** Keeping is one act. Hanging is one act and a choice of wall. Neither asks a question the app can answer.
5. **The work sets the room.** A picture shown large sits on its own mat colour, the one chosen for it on the wall. The
   app's own colours stay out of the way.
6. **Never a chore.** No streaks, no unread counts on art, no "complete your profile". What is waiting is offered once,
   quietly, and can wait for ever.
7. **Looking is free.** No page of the front of the house spends money by being opened. What costs says so first.
8. **The machinery has one door.** Queues, sources, logs and clients live under *Manage*. The front of the house
   mentions them only when something stops a picture reaching the person, and then in one sentence.
9. **True, or not there.** A missing fact is left out, never guessed and never shown as a blank. Words a model wrote are
   marked as such.

## How to tell whether it is working

Not by numbers. Nobody is measured here. Sit someone who likes art in front of it and watch:

- Within five seconds they are looking at a picture, and within a minute at one they had never seen.
- They get from a picture they like to another they like without typing.
- They can say, unprompted, one thing they learned.
- They put something on the wall without being told how.
- They open it again the next day without a reason.

## Evidence

Gathered by web search on 2026-12-23, mostly from search summaries and not from full papers: enough to choose a
direction by, not to quote. The ranking above is the builder's judgment.

- **One good thing a day, chosen, with a short story** is what people praise in DailyArt, and early MUBI was built on it
  (needs 1 and 2).
- **A search box is a stingy opening.** Whitelaw's "generous interfaces" (DHQ 9:1, 2015) argues that a collection
  should show itself before asking for a query. It is a design argument and not a user study, and he does not argue
  against search (need 3).
- **Words lengthen looking.** Studies report that descriptions raise viewing time and understanding, understanding more
  surely than liking (need 2). Visitors' median look in one museum study was 21 seconds (need 6).
- **People keep things when they are allowed to.** Rijksstudio reported more than 380,000 users with sets of their own
  (needs 4 and 8). That is adoption, not satisfaction.
- **Colour needs no vocabulary.** SMK and Google's Art Palette browse by it, and the Barnes lets the visitor slide from
  similar to surprising (need 3).
- **What Frame owners complain of** is a picture that looks like a lit screen, and art that vanished (needs 4 and 5).
- **Weaker than their reputation:** choice overload (a meta-analysis found a mean effect near zero) and the idea that a
  picture on the wall goes unseen after some weeks (no good study found). So "one good thing" rests on delight here, and
  not on a theory of overload. Novel visualisations did not raise engagement in the one study found, so a new view of
  the collection has to answer a real question ("how big is it?"), not just look clever.
