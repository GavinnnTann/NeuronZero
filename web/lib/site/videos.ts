// The pages' videos, on YouTube. Each slot shows its video once it has an
// ID - the part after "watch?v=" in the video's address, or after
// "youtu.be/" - and shows nothing until then.
//
//   https://www.youtube.com/watch?v=AbCdEfGhIjK  ->  overview: "AbCdEfGhIjK",
export const VIDEOS = {
  // The overview, under the hero: the two-minute explainer.
  overview: "IueqKoGuYrU",
  // The relay board chapter: the CNN reading a digit, uncut.
  relays: "AOPLpVsteMI",
  // The software chapter, side by side: the games, uncut.
  snake: "3MqPmwNC6-k",
  flappy: "CUo42pt2Y5Q",
} as const;

export type VideoSlot = keyof typeof VIDEOS;
