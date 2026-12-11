import { describe, expect, it } from 'vitest';
import { loginErrorText, loginHash, registerErrorText, safeNext } from './auth';

describe('safeNext', () => {
  it('accepts only values that start with #/', () => {
    expect(safeNext('#/trips')).toBe('#/trips');
    expect(safeNext('#/vehicles/4?pickupAt=2035-01-01T10:00:00Z&returnAt=2035-01-04T10:00:00Z')).toContain('#/vehicles/4');
    expect(safeNext('#/')).toBe('#/');
  });
  it('ignores everything else', () => {
    for (const bad of [null, '', '#', '/trips', 'trips', 'https://evil.example/', '//evil.example', 'javascript:alert(1)', ' #/trips', '#evil']) {
      expect(safeNext(bad)).toBeNull();
    }
  });
});

describe('loginHash', () => {
  it('encodes next and drops an unsafe one', () => {
    expect(loginHash('#/trips')).toBe('#/login?next=%23%2Ftrips');
    expect(loginHash('https://evil.example')).toBe('#/login');
    expect(loginHash(null, 'register')).toBe('#/register');
  });
});

describe('error texts', () => {
  it('login', () => {
    expect(loginErrorText('INVALID_CREDENTIALS')).toBe('Email or password is incorrect.');
    expect(loginErrorText('SOMETHING')).toBe('Could not log in. Please try again.');
    expect(loginErrorText(undefined)).toBe('Could not log in. Please try again.');
  });
  it('register', () => {
    expect(registerErrorText('INVALID_EMAIL')).toBe('Enter a valid email address.');
    expect(registerErrorText('WEAK_PASSWORD')).toBe('Password must be 8 to 128 characters.');
    expect(registerErrorText('EMAIL_TAKEN')).toBe('This email is already registered.');
    expect(registerErrorText('INVALID_CREDENTIALS')).toBe('Could not create the account. Please try again.');
    expect(registerErrorText(undefined)).toBe('Could not create the account. Please try again.');
  });
});
