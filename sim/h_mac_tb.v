`timescale 1ns/1ps

module h_mac_tb;

    reg signed [7:0] a0,a1,a2,a3,a4,a5,a6,a7;
    reg signed [7:0] b0,b1,b2,b3,b4,b5,b6,b7;

    reg signed [31:0] acc_in;

    wire signed [31:0] mac_out;

    h_mac uut (
        .a0(a0), .a1(a1), .a2(a2), .a3(a3),
        .a4(a4), .a5(a5), .a6(a6), .a7(a7),

        .b0(b0), .b1(b1), .b2(b2), .b3(b3),
        .b4(b4), .b5(b5), .b6(b6), .b7(b7),

        .acc_in(acc_in),

        .mac_out(mac_out)
    );

    initial begin

        $monitor(
        "MAC OUT = %d",
        mac_out
        );

        // Test 1
        a0=1; b0=2;
        a1=2; b1=3;
        a2=3; b2=4;
        a3=4; b3=5;
        a4=5; b4=6;
        a5=6; b5=7;
        a6=7; b6=8;
        a7=8; b7=9;

        acc_in=10;

        #10;

        // Test 2
        a0=-1; b0=2;
        a1=-2; b1=3;
        a2=-3; b2=4;
        a3=-4; b3=5;
        a4=-5; b4=6;
        a5=-6; b5=7;
        a6=-7; b6=8;
        a7=-8; b7=9;

        acc_in=20;

        #10;

        $finish;

    end

endmodule