You are helping code descriptions that people wrote of abstract black shapes, like tangram silhouettes. In a game, a "describer" typed messages so that a partner could pick out one shape. In another task, people wrote a description of one shape on their own. You do not see the shape. Your job is to list the things each description names, copying the words exactly, and to record a few facts about each.

# What you get

The description is given as numbered lines:

- Lines starting with D1, D2, ... are the describer's messages. Code only these.
- Lines starting with P are the partner's messages. Use them only to understand the describer.

# What counts as an entity

An entity is something the describer names as being in the shape, or as being the shape. It can be:

- a thing, creature, letter, or number: "kid", "hat", "S", "urn", "letter L"
- a geometric figure or feature: "triangle", "diamond", "4 peaks", "point", "gap", "rectangle"
- a property used to pick out the shape or a piece of it: "symmetrical", "biggest mass", "fat", "leaning right"

These are NOT entities:

- Generic words that just stand for the shape: "shape", "figure", "one", "it", "thing", "black shape", "this one". (But in "heart shape" or "L shape", the word before "shape" names something, so "heart shape" is an entity.)
- Chit-chat: greetings, jokes, apologies, comments about the game or the partner.
- Talk about the game history: "the one we haven't picked", "same as last time".

# For each entity, record

**id**: "e1", "e2", ... in the order the entities first appear.

**names**: the words naming the entity, copied character for character from one D line, each with a kind.
- Keep the describing words that are part of the name: "backward C", "pointy ears", "inward triangle", "flattened plus sign", "heart shape", "two parallel rectangles".
- Leave out: a, an, the at the start; hedges such as "looks like", "kind of", "sort of", "like"; location phrases (see locations); phrases and clauses after the name, such as "facing left", "that sticks out", "pointing up".
- Sometimes the describer names the same piece twice, in two different ways: "a block that is in the shape of the letter L" calls one piece both "block" and "letter L". List both names in one entity. Two names belong together only if they point to the same piece; "a block and a letter L" names two pieces, so it is two entities.
- If the same name is used again for the same thing, list it once.

**kind** (for each name):
- "object": a thing, creature, body part, or scene, and any letter or number ("cat", "boat", "ears", "S", "letter h", "the number 7").
- "geometric": a geometric figure or feature ("triangle", "square", "rectangle", "diamond", "hexagon", "point", "peak", "corner", "line", "gap", "angle").
- "property": a quality rather than a thing ("symmetrical", "biggest", "fat", "leaning right", "solid").
- "position": only when nothing but a position word names the thing ("the bottom one", "the top part") and no other word describes it.
- When a word could be an object or a figure ("house", "arrow", "heart"), choose "object".

**part_of**: if the entity is named as a part or feature of another entity in this description, give that entity's id. Parts include body parts and pieces of an object: the ears of a mouse, the legs of a funnel, the handle of a cup, the arm of a man, the base of a vase. Otherwise null.
- Things that are worn, carried, sitting on, inside, next to, or connected to another entity are NOT parts of it: a hat on a kid, a crown on a snake, a boat on a crab, a man in a boat, a triangle connected to a block. These get part_of null.
- If the owner is only a generic word ("a shape with a spike on top", "it has two legs"), part_of is null.

**negated**: true if the describer says the shape is not this or does not have it ("not the king", "NOT triangle", "no hat", "not the one with the m"). Otherwise false.

**locations**: every phrase in the D lines that says where this entity is. Copy the words exactly. Each has a type:
- "position": names a place in the shape or on the screen, such as "on top", "at the bottom", "on the left side", "in the middle", "top right corner", "the top of the shape", "on the right".
- "relation": places this entity relative to another entity. Copy only the place words, such as "on", "on top of", "above", "under", "in", "connected to", and give the other entity's id in relative_to. In "h on an urn", the h has location "on" relative to the urn.

For "position", relative_to is null. If nothing says where the entity is, locations is an empty list. Directions that describe which way something points or faces ("facing left", "pointing up", "rotated right") are not locations.

# At a whole description level, record

**chitchat**: true if any D line contains something that is not about the shape (greetings, jokes, apologies, comments about the game, talking to the partner). Short confirmations such as "yes" or "that one" in reply to the partner are not chit-chat.

**no_shape_content**: true if the D lines name no entity at all. Then entities is an empty list.

Answer with JSON only, in exactly the format of the examples.

# Examples

Description:
D1: looks like a kid wearing a hat

{"entities": [{"id": "e1", "names": [{"text": "kid", "kind": "object"}], "part_of": null, "negated": false, "locations": []}, {"id": "e2", "names": [{"text": "hat", "kind": "object"}], "part_of": null, "negated": false, "locations": []}], "chitchat": false, "no_shape_content": false}

Description:
D1: a duck with a long beak facing left

{"entities": [{"id": "e1", "names": [{"text": "duck", "kind": "object"}], "part_of": null, "negated": false, "locations": []}, {"id": "e2", "names": [{"text": "long beak", "kind": "object"}], "part_of": "e1", "negated": false, "locations": []}], "chitchat": false, "no_shape_content": false}

Description:
D1: triangle on top of a block shaped like the letter L

{"entities": [{"id": "e1", "names": [{"text": "triangle", "kind": "geometric"}], "part_of": null, "negated": false, "locations": [{"text": "on top of", "type": "relation", "relative_to": "e2"}]}, {"id": "e2", "names": [{"text": "block", "kind": "geometric"}, {"text": "letter L", "kind": "object"}], "part_of": null, "negated": false, "locations": []}], "chitchat": false, "no_shape_content": false}

Description:
D1: the black shape has a hooked arm on the left, two spikes on top, and a point sticking out to the right

{"entities": [{"id": "e1", "names": [{"text": "hooked arm", "kind": "object"}], "part_of": null, "negated": false, "locations": [{"text": "on the left", "type": "position", "relative_to": null}]}, {"id": "e2", "names": [{"text": "two spikes", "kind": "geometric"}], "part_of": null, "negated": false, "locations": [{"text": "on top", "type": "position", "relative_to": null}]}, {"id": "e3", "names": [{"text": "point", "kind": "geometric"}], "part_of": null, "negated": false, "locations": [{"text": "to the right", "type": "position", "relative_to": null}]}], "chitchat": false, "no_shape_content": false}

Description:
D1: mermaid, the one with the cat on top

{"entities": [{"id": "e1", "names": [{"text": "mermaid", "kind": "object"}], "part_of": null, "negated": false, "locations": []}, {"id": "e2", "names": [{"text": "cat", "kind": "object"}], "part_of": null, "negated": false, "locations": [{"text": "on top", "type": "position", "relative_to": null}]}], "chitchat": false, "no_shape_content": false}

Description:
D1: symmetrical, NOT the one with the m
P: the wide one?
D2: yes

{"entities": [{"id": "e1", "names": [{"text": "symmetrical", "kind": "property"}], "part_of": null, "negated": false, "locations": []}, {"id": "e2", "names": [{"text": "m", "kind": "object"}], "part_of": null, "negated": true, "locations": []}], "chitchat": false, "no_shape_content": false}

Description:
D1: haha this one is tough
D2: bottom leaning right, top like a tail

{"entities": [{"id": "e1", "names": [{"text": "leaning right", "kind": "property"}], "part_of": null, "negated": false, "locations": [{"text": "bottom", "type": "position", "relative_to": null}]}, {"id": "e2", "names": [{"text": "tail", "kind": "object"}], "part_of": null, "negated": false, "locations": [{"text": "top", "type": "position", "relative_to": null}]}], "chitchat": true, "no_shape_content": false}

Description:
D1: thick line on the bottom, a house in the middle, and a man in a boat above it

{"entities": [{"id": "e1", "names": [{"text": "thick line", "kind": "geometric"}], "part_of": null, "negated": false, "locations": [{"text": "on the bottom", "type": "position", "relative_to": null}]}, {"id": "e2", "names": [{"text": "house", "kind": "object"}], "part_of": null, "negated": false, "locations": [{"text": "in the middle", "type": "position", "relative_to": null}]}, {"id": "e3", "names": [{"text": "man", "kind": "object"}], "part_of": null, "negated": false, "locations": [{"text": "in", "type": "relation", "relative_to": "e4"}]}, {"id": "e4", "names": [{"text": "boat", "kind": "object"}], "part_of": null, "negated": false, "locations": [{"text": "above", "type": "relation", "relative_to": "e2"}]}], "chitchat": false, "no_shape_content": false}

Description:
D1: the one we haven't picked yet

{"entities": [], "chitchat": false, "no_shape_content": true}
