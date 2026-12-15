import { describe, expect, it } from 'vitest';
import { isStaff, isTokenShape, loginErrorText, loginHash, registerErrorText, safeNext, tokenRole } from './auth';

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

describe('safeNext and the auth pages', () => {
  it('never points back at login or register', () => {
    for (const bad of ['#/login', '#/register', '#/login?next=%23%2Ftrips', '#/register?x=1']) expect(safeNext(bad)).toBeNull();
    expect(loginHash('#/login')).toBe('#/login');
  });
});

describe('isTokenShape', () => {
  it('accepts three base64url parts', () => {
    expect(isTokenShape('aB-_9.cD-_9.eF-_9')).toBe(true);
  });
  it('rejects anything else', () => {
    for (const bad of ['', 'not.a', 'a.b.c.d', 'a..c', '.b.c', 'a.b.', 'a.b.c=', 'a b.c.d', 'a.b.\u00e9', 'a.b.\u4e2d', 'a.b.c\n']) expect(isTokenShape(bad)).toBe(false);
  });
  it('rejects more than 4096 characters', () => {
    const part = (n: number) => 'a'.repeat(n);
    expect(isTokenShape(`${part(4000)}.${part(46)}.${part(48)}`)).toBe(true); // 4096
    expect(isTokenShape(`${part(4000)}.${part(47)}.${part(48)}`)).toBe(false); // 4097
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

describe('tokenRole', () => {
  const token = (payload: object) => `h.${btoa(JSON.stringify(payload)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')}.s`;
  it('reads the role, whatever the padding', () => {
    for (const sub of ['1', '12', '123', '1234']) expect(tokenRole(token({ sub, role: 'STAFF' }))).toBe('STAFF');
  });
  it('a token without a role, or one that cannot be read, is a customer', () => {
    expect(tokenRole(token({ sub: '1' }))).toBe('CUSTOMER');
    expect(tokenRole('a.b.c')).toBe('CUSTOMER');
    expect(tokenRole(null)).toBeNull();
  });
  it('only STAFF and ADMIN see the counter', () => {
    expect(['CUSTOMER', 'STAFF', 'ADMIN', 'OWNER'].map((role) => isStaff(token({ role })))).toEqual([false, true, true, false]);
    expect(isStaff(null)).toBe(false);
  });
});
