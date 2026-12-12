import * as Dial from "./Dial";
import * as KnowMe from "./KnowMe";
import * as Mines from "./Mines";

// Each game: Host and Reveal fill the shared screen, Player fills the phone,
// and result() words the phone's end-of-round screen.
export const DUEL_VIEWS = { knowme: KnowMe, dial: Dial, mines: Mines };
