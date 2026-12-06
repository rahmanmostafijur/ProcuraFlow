const NOON = 12;
const EVENING_START = 18;

/** "Good morning, Maya": a time-of-day greeting from the browser clock and the first word of the person's name. */
export function greetingFor(now: Date, fullName: string | null | undefined): string {
  const hour = now.getHours();
  const timeOfDay = hour < NOON ? "Good morning" : hour < EVENING_START ? "Good afternoon" : "Good evening";
  const firstName = fullName?.trim().split(/\s+/)[0];
  return firstName ? `${timeOfDay}, ${firstName}` : timeOfDay;
}
