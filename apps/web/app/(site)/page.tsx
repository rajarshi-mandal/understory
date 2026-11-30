import { CallToAction } from "@/components/story/CallToAction";
import { Hero } from "@/components/story/Hero";
import { Loop } from "@/components/story/Loop";
import { SpreadStory } from "@/components/story/SpreadStory";
import { Stewards } from "@/components/story/Stewards";
import { readStoryEnding } from "@/lib/data/read-story";

export default function StoryPage() {
  return (
    <main>
      <Hero />
      <SpreadStory ending={readStoryEnding()} />
      <Stewards />
      <Loop />
      <CallToAction />
    </main>
  );
}
