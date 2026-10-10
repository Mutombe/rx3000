/**
 * The one environment variable this package reads.
 *
 * NOT @types/node. Nothing here runs on Node; it runs on a handset, and
 * Expo's babel plugin INLINES `process.env.EXPO_PUBLIC_*` at build time, so
 * the name below is a literal by the time the bundle exists. Pulling in
 * Node's library to describe it would also declare `fs`, `child_process` and
 * the rest as available to a patient's phone, which is the opposite of true
 * and is exactly the kind of thing a typechecker is for.
 *
 * Optional because it is: with nothing set the client falls back to the live
 * API, which is what makes a handset with no `.env` work.
 */
declare const process: {
  env: {
    EXPO_PUBLIC_API_URL?: string;
  };
};
