// SPDX-License-Identifier: LicenseRef-PolyForm-Noncommercial-1.0.0
package cloudtouareg.sense;

import java.io.*;

/** Offline regression for the onboard fuel-consumption snapshot fields. */
public final class CloudSenseConsumptionTest {
    public static void main(String[] args) throws Exception {
        if (args.length != 1)
            throw new IllegalArgumentException("usage: CloudSenseConsumptionTest <probe_consumption.json>");
        File f = new File(args[0]);
        byte[] buf = new byte[(int) f.length()];
        DataInputStream in = new DataInputStream(new FileInputStream(f));
        try { in.readFully(buf); } finally { in.close(); }
        String raw = new String(buf, "UTF-8");
        String out = CloudSenseSnapshot.build(raw);
        String[] must = {
            "\"dashValid\":true",
            "\"currentConsumption\":8.5,\"currentConsumptionUnit\":0",
            "\"shortTermAvgConsumption\":9.1,\"shortTermAvgConsumptionUnit\":0",
            "\"cycleAvgConsumption\":8.7,\"cycleAvgConsumptionUnit\":0",
            "\"longTermAvgConsumption\":9.3,\"longTermAvgConsumptionUnit\":0",
        };
        for (int i = 0; i < must.length; i++)
            if (out.indexOf(must[i]) < 0)
                throw new AssertionError("missing " + must[i] + " in " + out);

        // 3277.0 is the head unit's invalid sentinel for an average.
        String invalid = raw.replace("9.1", "3277.0");
        String invalidOut = CloudSenseSnapshot.build(invalid);
        String nullPair = "\"shortTermAvgConsumption\":null,\"shortTermAvgConsumptionUnit\":null";
        if (invalidOut.indexOf(nullPair) < 0)
            throw new AssertionError("sentinel was not rejected: " + invalidOut);
        System.out.println("CloudSenseConsumptionTest PASS");
    }
}
