`timescale 1ns/1ps

module dadda_4bit_tb;

    reg [3:0] a;
    reg [3:0] b;

    wire [7:0] product;

    dadda_4bit uut (
        .a(a),
        .b(b),
        .product(product)
    );

    initial begin

        $monitor("A=%d B=%d | Product=%d",
                 a, b, product);

        a = 4'd3;
        b = 4'd4;
        #10;

        a = 4'd5;
        b = 4'd6;
        #10;

        a = 4'd9;
        b = 4'd7;
        #10;

        a = 4'd15;
        b = 4'd15;
        #10;

        $finish;

    end

endmodule