// The pages' videos, on YouTube. Each slot shows its video once it has an
// ID - the part after "watch?v=" in the video's address, or after
// "youtu.be/" - and shows nothing until then.
//
//   https://www.youtube.com/watch?v=AbCdEfGhIjK  ->  overview: "AbCdEfGhIjK",
export const VIDEOS = {
  // The overview, under the hero: the board reading a handwritten digit.
  overview: "",
  // The relay board chapter: the board powering up and calibrating, or a
  // CNN reading from another angle.
  relays: "",
  // The software chapter: Snake or Flappy Bird on the relays.
  games: "",
} as const;

export type VideoSlot = keyof typeof VIDEOS;
