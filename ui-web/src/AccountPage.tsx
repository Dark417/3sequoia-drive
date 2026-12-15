import { useEffect, useState, type FormEvent } from 'react';
import { ApiError, failureText, gql } from './graphql';

interface Profile {
  fullName: string;
  phone: string;
  licenseNumber: string | null;
  licenseExpiresOn: string | null;
}

const PROFILE = `profile { fullName phone licenseNumber licenseExpiresOn }`;
const LOAD = `query Account { me { ${PROFILE} } }`;
const SAVE = `mutation SaveProfile($i: ProfileInput!) { updateProfile(input: $i) { ${PROFILE} } }`;
const EMPTY: Profile = { fullName: '', phone: '', licenseNumber: null, licenseExpiresOn: null };

export default function AccountPage() {
  const [profile, setProfile] = useState<Profile | null>(null); // null = loading
  const [loadError, setLoadError] = useState('');
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let current = true;
    gql<{ me: { profile: Profile | null } | null }>(LOAD)
      .then((d) => current && setProfile(d.me?.profile ?? EMPTY))
      .catch((e) => current && setLoadError(failureText(e, 'Could not load your account. Please try again.')));
    return () => {
      current = false;
    };
  }, []);

  function change(values: Partial<Profile>) {
    setProfile((p) => p && { ...p, ...values });
    setSaved(false);
  }

  async function save(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setSaved(false);
    setError(null);
    try {
      const d = await gql<{ updateProfile: { profile: Profile } }>(SAVE, { i: profile });
      setProfile(d.updateProfile.profile);
      setSaved(true);
    } catch (err) {
      setError(
        failureText(
          err,
          (err as ApiError).code === 'INVALID_PROFILE'
            ? 'Enter your name and phone number, and check the license fields.'
            : 'Could not save your account. Please try again.',
        ),
      );
    } finally {
      setBusy(false);
    }
  }

  if (loadError) return <p className="notice error" role="alert">{loadError}</p>;
  if (!profile) return <p className="notice">Loading your account…</p>;
  // An empty license field means "not on file" (null), not an empty text, which the server refuses.
  return (
    <form className="auth" noValidate onSubmit={save}>
      <h2>My account</h2>
      <label>
        Full name
        <input autoComplete="name" data-testid="profile-name" value={profile.fullName} disabled={busy} onChange={(e) => change({ fullName: e.target.value })} />
      </label>
      <label>
        Phone
        <input type="tel" autoComplete="tel" data-testid="profile-phone" value={profile.phone} disabled={busy} onChange={(e) => change({ phone: e.target.value })} />
      </label>
      <label>
        Driving license number (optional)
        <input data-testid="profile-license-number" value={profile.licenseNumber ?? ''} disabled={busy} onChange={(e) => change({ licenseNumber: e.target.value || null })} />
      </label>
      <label>
        License expires on (optional)
        <input type="date" data-testid="profile-license-expires" value={profile.licenseExpiresOn ?? ''} disabled={busy} onChange={(e) => change({ licenseExpiresOn: e.target.value || null })} />
      </label>
      {error && <p className="notice error" data-testid="profile-error" role="alert">{error}</p>}
      {saved && <p className="saved" data-testid="profile-saved" role="status">Saved.</p>}
      <button type="submit" className="primary" data-testid="profile-save" disabled={busy}>Save</button>
    </form>
  );
}
