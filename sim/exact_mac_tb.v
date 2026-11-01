`timescale 1ns/1ps

module exact_mac_tb;

    reg signed [7:0] a;
    reg signed [7:0] b;
    reg signed [31:0] acc_in;

    wire signed [31:0] mac_out;

    exact_mac uut (
        .a(a),
        .b(b),
        .acc_in(acc_in),
        .mac_out(mac_out)
    );

    initial begin

        $monitor("Time=%0t A=%d B=%d ACC=%d MAC=%d",
                  $time, a, b, acc_in, mac_out);

        a = 8'sd3;
        b = 8'sd4;
        acc_in = 32'sd5;

        #10;

        a = 8'sd10;
        b = 8'sd5;
        acc_in = 32'sd20;

        #10;

        a = -8'sd3;
        b = 8'sd4;
        acc_in = 32'sd5;

        #10;

        a = -8'sd5;
        b = -8'sd6;
        acc_in = 32'sd10;

        #10;

        $finish;

    end

endmodule