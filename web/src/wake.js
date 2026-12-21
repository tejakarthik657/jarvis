// Hands-free listening only ACTS on speech meant for Jarvis. Everything else (a video script you are recording, a
// conversation in the room, a TV) is ignored: it is not answered and not saved to the chat.
//   addressed:  the sentence starts with the assistant's name ("Hey Jarvis, ..."), in English, Telugu or Hindi.
//               The speech recognizer spells the name many ways ("Hey Jarvise", "హే జార్విస్"), so the first words
//               are compared by edit distance, not exact text.
//   follow-up:  within FOLLOW_UP_S of its last answer, you can keep talking without the name
export const FOLLOW_UP_S = 25;
const GREET = new Set(["hey", "hi", "hello", "ok", "okay", "yo", "hai", "hay", "హే", "హేయ్", "హాయ్", "ఓకే", "హలో", "हे", "हाय", "ओके"]);
const JARVIS = ["jarvis", "jarvise", "jarvys", "javis", "jarves", "జార్విస్", "जार्विस"];

function distance(a, b) {
  const x = [...a], y = [...b];
  let prev = Array.from({ length: y.length + 1 }, (_, i) => i);
  for (let i = 1; i <= x.length; i++) {
    const cur = [i];
    for (let j = 1; j <= y.length; j++) cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x[i - 1] === y[j - 1] ? 0 : 1));
    prev = cur;
  }
  return prev[y.length];
}
const near = (word, names) => names.some((n) => distance(word, n) <= (n.length >= 6 ? 2 : 1));

export function wakeReason(text) {
  const raw = (text || "").trim().toLowerCase();
  const words = raw.replace(/[^\p{L}\p{M}\s]/gu, " ").split(/\s+/).filter(Boolean);
  if (!words.length) return "";
  const greeted = GREET.has(words[0]);
  const at = greeted ? 1 : 0;
  const w1 = words[at] || "", w12 = (words[at] || "") + (words[at + 1] || "");
  if (near(w1, JARVIS) || near(w12, JARVIS)) return greeted ? "greeting + name" : "name first";
  return "";
}

export const isActivatePhrase = (text) => /\b(?:jarvis|jarvise|jarvys|javis|jarves)\b[\s,.!?]*\b(?:karthik|karthick|kartik|karthic|carthik)\s+(?:here|is here|speaking)\b/iu.test(text || "");
export const isSleepPhrase = (text) => /\b(?:(?:jarvis|jarvise|jarvys|javis|jarves)[\s,.!?]*(?:see\s+(?:you|u)\s+later|bye|goodbye|good\s*night|go to sleep|sleep now|shut down|stop listening)|(?:see\s+(?:you|u)\s+later|bye|goodbye|good\s*night)[\s,.!?]*(?:jarvis|jarvise|jarvys|javis|jarves))\b/iu.test(text || "");

export function addressed(text, lastExchangeMs = 0) {
  if (!(text || "").trim()) return false;
  if (wakeReason(text)) return true;                            // the name at the very start of the sentence
  return Date.now() - lastExchangeMs < FOLLOW_UP_S * 1000;     // a follow-up to what it just said
}
