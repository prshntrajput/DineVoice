import type { Category, Sentiment, Status } from "./api";

// "Record" makes TypeScript complain when our API gets a new value and this list does not.
export const CATEGORIES: Record<Category, string> = {
  food_quality: "Food",
  drink_quality: "Drinks",
  ingredient_quality: "Ingredients",
  consistency: "Not like last time",
  service: "Service",
  waiting_time: "Waiting time",
  cleanliness: "Cleanliness",
  ambience: "Atmosphere",
  price: "Price",
  order_accuracy: "Wrong order",
  other: "Other",
};

export const SENTIMENTS: Record<Sentiment, string> = {
  negative: "Bad",
  positive: "Good",
  neutral: "Neutral",
};

export const STATUSES: Record<Status, string> = {
  done: "Finished",
  needs_review: "Needs your help",
  queued: "Waiting",
  processing: "Being read",
  failed: "Could not be read",
};
