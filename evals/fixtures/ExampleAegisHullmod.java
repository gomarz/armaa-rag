// Original fixture code for CI — deliberately shaped like a Starsector hullmod
// but written from scratch so nothing decompiled ever lands in the repo.
package fixtures;

import java.util.HashMap;
import java.util.Map;

public class ExampleAegisHullmod {

    private static final float DAMAGE_REDUCTION = 0.15f;
    private final Map<String, Float> bonuses = new HashMap<String, Float>();

    public ExampleAegisHullmod() {
        bonuses.put("shield", 0.1f);
    }

    public void applyEffectsAfterShipCreation(String shipId) {
        // Attach an engine-wide damage listener when the ship spawns.
        registerDamageListener(shipId);
        bonuses.put(shipId, DAMAGE_REDUCTION);
    }

    public float modifyDamageTaken(String shipId, float rawDamage) {
        Float reduction = bonuses.get(shipId);
        if (reduction == null) {
            return rawDamage;
        }
        return rawDamage * (1f - reduction);
    }

    private void registerDamageListener(String shipId) {
        // Placeholder: in the real mod this hooks CombatEngineAPI listeners.
        System.out.println("listener registered for " + shipId);
    }

    public void advance(float amount) {
        // Per-frame update loop, kept trivial for the fixture.
        if (amount <= 0f) {
            return;
        }
        for (Map.Entry<String, Float> e : bonuses.entrySet()) {
            float decayed = e.getValue() * 0.999f;
            e.setValue(decayed);
        }
    }

    // Padding methods so the class exceeds small_class_max_lines and
    // exercises the per-method chunking path rather than the small-class path.
    public int paddingOne(int x) {
        int total = 0;
        for (int i = 0; i < x; i++) {
            total += i * 2;
        }
        return total;
    }

    public int paddingTwo(int x) {
        int total = 1;
        for (int i = 1; i <= x; i++) {
            total *= i;
        }
        return total;
    }

    public int paddingThree(int x) {
        int total = 0;
        for (int i = 0; i < x; i++) {
            if (i % 2 == 0) {
                total += i;
            } else {
                total -= i;
            }
        }
        return total;
    }
}
