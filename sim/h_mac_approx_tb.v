`timescale 1ns/1ps

module h_mac_approx_tb;

    reg signed [7:0] a0,a1,a2,a3,a4,a5,a6,a7;
    reg signed [7:0] b0,b1,b2,b3,b4,b5,b6,b7;

    reg signed [31:0] acc_in;

    wire signed [31:0] mac_out;

    h_mac_approx uut (
        .a0(a0), .a1(a1), .a2(a2), .a3(a3),
        .a4(a4), .a5(a5), .a6(a6), .a7(a7),

        .b0(b0), .b1(b1), .b2(b2), .b3(b3),
        .b4(b4), .b5(b5), .b6(b6), .b7(b7),

        .acc_in(acc_in),

        .mac_out(mac_out)
    );

    initial begin

        $monitor("Approximate MAC OUT = %d", mac_out);

        // Test 1
        a0=5;  b0=-6;
        a1=5;  b1=-6;
        a2=5;  b2=-6;
        a3=5;  b3=-6;
        a4=5;  b4=-6;
        a5=5;  b5=-6;
        a6=5;  b6=-6;
        a7=5;  b7=-6;

        acc_in=0;

        #10;

        // Test 2
        a0=-5; b0=-6;
        a1=-5; b1=-6;
        a2=-5; b2=-6;
        a3=-5; b3=-6;
        a4=-5; b4=-6;
        a5=-5; b5=-6;
        a6=-5; b6=-6;
        a7=-5; b7=-6;

        acc_in=0;

        #10;

        $finish;

    end

endmodule