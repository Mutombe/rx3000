/**
 * Where the session token lives between launches.
 *
 * SecureStore rather than AsyncStorage: this token is the whole of somebody's
 * access to their own medical record for thirty days, and the difference
 * between the two is whether it sits in the keystore or in a file any other
 * process on a rooted handset can read.
 */
import * as SecureStore from "expo-secure-store";

const TOKEN = "rx5000.session";

export async function remember(token: string) {
  await SecureStore.setItemAsync(TOKEN, token);
}

export async function recall(): Promise<string | null> {
  try {
    return await SecureStore.getItemAsync(TOKEN);
  } catch {
    // A handset with no keystore, or one that has just been restored from a
    // backup the keys did not come with. Signing in again is the right
    // answer and is not an error worth showing anybody.
    return null;
  }
}

export async function forget() {
  await SecureStore.deleteItemAsync(TOKEN).catch(() => {});
}
